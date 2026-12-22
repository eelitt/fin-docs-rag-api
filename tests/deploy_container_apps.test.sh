#!/usr/bin/env bash
set -euo pipefail

export IMAGE='ghcr.io/example/project:candidate@sha256:0123456789abcdef'
export WEB_APP=web WORKER_APP=worker GITHUB_RUN_ID=123 GITHUB_RUN_ATTEMPT=1
export PRODUCTION_ENTRA_API_AUDIENCE=example PRODUCTION_ENTRA_API_SCOPE=api://example/access
state_dir=$(mktemp -d)
trap 'rmdir "$state_dir"' EXIT
export state_dir

az() {
    local name= revision= query= suffix= variable
    local -a arguments=("$@")
    while (( $# )); do
        variable=$1
        case $variable in
            --name|--revision|--query|--revision-suffix)
                case $variable in
                    --name) name=$2 ;;
                    --revision) revision=$2 ;;
                    --query) query=$2 ;;
                    --revision-suffix) suffix=$2 ;;
                esac
                shift
                ;;
        esac
        shift
    done
    case "${arguments[*]:0:3}" in
        'containerapp update --name')
            [[ " ${arguments[*]} " == *" POSTGRES_SSLROOTCERT=/app/.venv/lib/python3.12/site-packages/certifi/cacert.pem "* ]]
            [[ $name != web || " ${arguments[*]} " == *" ENTRA_API_SCOPE=api://example/access "* ]]
            : > "$state_dir/$name"
            ;;
        'containerapp revision copy')
            [[ " ${arguments[*]} " == *' --from-revision web--previous '* ]]
            [[ $suffix == run-123-1-rollback ]]
            : > "$state_dir/rollback"
            ;;
        *)
            case $query in
                properties.latestReadyRevisionName)
                    if [[ $name == web && -f $state_dir/rollback ]]; then
                        echo web--run-123-1-rollback
                    elif [[ -f $state_dir/$name && ( $name == worker || $scenario != old-live ) ]]; then
                        echo "$name--run-123-1"
                    else
                        echo "$name--previous"
                    fi
                    ;;
                properties.configuration.activeRevisionsMode) echo Single ;;
                properties.configuration.ingress.fqdn) echo production.example.test ;;
                properties.fqdn) echo candidate.example.test ;;
                properties.active) echo true ;;
                'properties.template.containers[0].image')
                    if [[ $name == worker && $scenario == wrong-worker ]]; then echo wrong; else echo "$IMAGE"; fi
                    ;;
                *probes*) echo /ready ;;
                *) echo "Unexpected Azure query $query on $revision" >&2; return 2 ;;
            esac
            ;;
    esac
}

curl() {
    if [[ ${*: -1} == 'https://candidate.example.test/ready' && $scenario != success ]]; then
        echo 503
    else
        echo 200
    fi
}

sleep() { SECONDS=$((SECONDS + 120)); }
export -f az curl sleep

for scenario in old-live candidate-unready wrong-worker success; do
    export scenario
    mkdir "$state_dir/$scenario"
    if output=$(state_dir="$state_dir/$scenario" bash scripts/deploy_container_apps.sh); then
        [[ $scenario == success ]]
        [[ $output == *'Production is serving web--run-123-1'* ]]
    else
        [[ $scenario != success ]]
        case $scenario in
            old-live) [[ $output == *'Azure latest ready web revision: web--previous'* ]] ;;
            candidate-unready) [[ $output == *'Restored web--previous as web--run-123-1-rollback'* ]] ;;
            wrong-worker) [[ ! -f $state_dir/$scenario/web ]] ;;
        esac
    fi
    for file in "$state_dir/$scenario"/*; do
        if [[ -f $file ]]; then rm -- "$file"; fi
    done
    rmdir "$state_dir/$scenario"
done
