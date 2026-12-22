#!/usr/bin/env bash
set -euo pipefail

resource_group=rg-fin-docs-rag
ca_bundle=/app/.venv/lib/python3.12/site-packages/certifi/cacert.pem
suffix="run-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
worker_candidate="${WORKER_APP}--${suffix}"
web_candidate="${WEB_APP}--${suffix}"

app_property() {
    az containerapp show --name "$1" --resource-group "$resource_group" --query "$2" --output tsv --only-show-errors
}

revision_property() {
    az containerapp revision show --name "$1" --revision "$2" --resource-group "$resource_group" \
        --query "$3" --output tsv --only-show-errors
}

ready_revision() {
    app_property "$1" properties.latestReadyRevisionName
}

wait_for_revision() {
    local app=$1 revision=$2 deadline=$3
    while (( SECONDS < deadline )); do
        if [[ $(ready_revision "$app") == "$revision" ]] &&
            [[ $(revision_property "$app" "$revision" 'properties.template.containers[0].image') == "$IMAGE" ]] &&
            [[ $(revision_property "$app" "$revision" properties.active) == true ]]; then
            return 0
        fi
        sleep 10
    done
    return 1
}

http_ok() {
    [[ $(curl --silent --show-error --max-time 10 --output /dev/null --write-out '%{http_code}' "$1") == 200 ]]
}

report_revisions() {
    echo "Last verified web revision: $previous_web"
    echo "Previous worker revision: $previous_worker"
    echo "Azure latest ready web revision: $(ready_revision "$WEB_APP" || true)"
    echo "Azure latest ready worker revision: $(ready_revision "$WORKER_APP" || true)"
}

previous_web=$(ready_revision "$WEB_APP")
previous_worker=$(ready_revision "$WORKER_APP")
web_host=$(app_property "$WEB_APP" properties.configuration.ingress.fqdn)
if [[ -z $previous_web || -z $previous_worker || -z $web_host ]] ||
    [[ $(app_property "$WEB_APP" properties.configuration.activeRevisionsMode) != Single ]] ||
    [[ $(app_property "$WORKER_APP" properties.configuration.activeRevisionsMode) != Single ]] ||
    [[ $(revision_property "$WEB_APP" "$previous_web" "properties.template.containers[0].probes[?type=='Readiness'].httpGet.path | [0]") != /ready ]]; then
    echo 'Production release requires two single-revision apps and the full /ready web ingress probe.' >&2
    exit 1
fi

web_settings=("POSTGRES_SSLROOTCERT=$ca_bundle")
for setting in ENTRA_API_AUDIENCE ENTRA_API_SCOPE; do
    variable="PRODUCTION_$setting"
    if [[ -n ${!variable:-} ]]; then
        web_settings+=("$setting=${!variable}")
    elif [[ -z $(app_property "$WEB_APP" "properties.template.containers[0].env[?name=='$setting'].value | [0]") ]]; then
        echo "Configure $variable on the production GitHub environment before deploying." >&2
        exit 1
    fi
done

if ! az containerapp update --name "$WORKER_APP" --resource-group "$resource_group" --image "$IMAGE" \
    --revision-suffix "$suffix" --set-env-vars "POSTGRES_SSLROOTCERT=$ca_bundle" --output none --only-show-errors ||
    ! wait_for_revision "$WORKER_APP" "$worker_candidate" "$((SECONDS + 600))"; then
    echo "Worker revision $worker_candidate did not become ready on the expected image." >&2
    report_revisions
    exit 1
fi

web_ready() {
    local deadline=$1 candidate_host
    wait_for_revision "$WEB_APP" "$web_candidate" "$deadline" || return 1
    candidate_host=$(revision_property "$WEB_APP" "$web_candidate" properties.fqdn) || return 1
    [[ -n $candidate_host ]] || return 1
    while (( SECONDS < deadline )); do
        if http_ok "https://$candidate_host/ready" && http_ok "https://$web_host/ready" &&
            http_ok "https://$web_host/sign-in/config" && [[ $(ready_revision "$WEB_APP") == "$web_candidate" ]]; then
            return 0
        fi
        sleep 10
    done
    return 1
}

if az containerapp update --name "$WEB_APP" --resource-group "$resource_group" --image "$IMAGE" \
    --revision-suffix "$suffix" --set-env-vars "${web_settings[@]}" --output none --only-show-errors &&
    web_ready "$((SECONDS + 600))"; then
    echo "Production is serving $web_candidate with worker $worker_candidate."
    exit 0
fi

echo "Web revision $web_candidate did not pass production verification." >&2
current_web=$(ready_revision "$WEB_APP" || true)
if [[ $current_web == "$web_candidate" ]]; then
    rollback_suffix="${suffix}-rollback"
    rollback_revision="${WEB_APP}--${rollback_suffix}"
    if az containerapp revision copy --name "$WEB_APP" --resource-group "$resource_group" \
        --from-revision "$previous_web" --revision-suffix "$rollback_suffix" --output none --only-show-errors; then
        deadline=$((SECONDS + 600))
        while (( SECONDS < deadline )); do
            if [[ $(ready_revision "$WEB_APP") == "$rollback_revision" ]] && http_ok "https://$web_host/ready"; then
                echo "Restored $previous_web as $rollback_revision."
                break
            fi
            sleep 10
        done
    fi
    if [[ $(ready_revision "$WEB_APP" || true) != "$rollback_revision" ]] || ! http_ok "https://$web_host/ready"; then
        echo 'Web rollback could not be verified.' >&2
    fi
fi
report_revisions
exit 1
