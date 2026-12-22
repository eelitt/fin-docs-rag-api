import assert from "node:assert/strict";
import test from "node:test";
import { InteractionRequiredAuthError } from "@azure/msal-browser";
import { authHeaders, openClient } from "./src/session.js";

const origin = "https://example.test";
const scope = "api://example/access";
const config = { client_id: "spa", authority: "https://login.example.test/tenant", api_scope: scope };

function clientWith(t, overrides = {}) {
  t.mock.method(globalThis, "fetch", async (path) => {
    assert.equal(path, "/sign-in/config");
    return { ok: true, json: async () => config };
  });
  const client = {
    initialize: async () => {},
    handleRedirectPromise: async () => null,
    getAllAccounts: () => [],
    ...overrides,
  };
  return openClient({ origin, createClient: (options) => {
    assert.equal(options.auth.redirectUri, `${origin}/`);
    return client;
  } });
}

test("signed-out initialization keeps the configured API scope for sign-in", async (t) => {
  const opened = await clientWith(t);
  assert.equal(opened.user, null);
  assert.deepEqual(opened.scopes, [scope]);
  assert.ok(opened.client);
});

test("silent renewal uses the API scope and signals when Entra requires interaction", async (t) => {
  const account = { username: "user@example.test" };
  let tokenRequests = 0;
  const opened = await clientWith(t, {
    getAllAccounts: () => [account],
    setActiveAccount: (active) => assert.equal(active, account),
    acquireTokenSilent: async (request) => {
      assert.deepEqual(request, { account, scopes: [scope] });
      tokenRequests += 1;
      if (tokenRequests > 2) throw new InteractionRequiredAuthError("interaction_required");
      return { accessToken: "api-token" };
    },
  });
  assert.deepEqual(await authHeaders(opened.user), { Authorization: "Bearer api-token" });
  const signInAgain = t.mock.fn();
  assert.equal(await opened.user.accessToken(signInAgain), "");
  assert.equal(signInAgain.mock.callCount(), 1);
});
