import { InteractionRequiredAuthError, PublicClientApplication } from "@azure/msal-browser";
import { useEffect, useRef, useState } from "react";

let opening;

export async function authHeaders(user) {
  const token = await user?.accessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function useSession() {
  const [session, setSession] = useState({ ready: false, user: null, problem: "", role: "" });
  const clientRef = useRef(null);

  useEffect(() => {
    let stop = false;
    opening = opening || openClient();
    opening
      .then(async (opened) => {
        if (stop) return;
        clientRef.current = opened;
        const signedOut = { ready: true, user: null, problem: "Sign in again to continue.", role: "" };
        let interactionRequired = false;
        const user = opened.user && {
          ...opened.user,
          accessToken: () => opened.user.accessToken(() => {
            interactionRequired = true;
            if (!stop) setSession((current) => current.user === user ? signedOut : current);
          }),
        };
        let role = "";
        if (user) {
          try {
            role = await readRole(user);
          } catch {
            role = "";
          }
        }
        if (!stop) setSession(interactionRequired ? signedOut : { ready: true, user, problem: opened.problem || "", role });
      })
      .catch((error) => {
        if (!stop) setSession({ ready: true, user: null, problem: failureText(error), role: "" });
      });
    return () => {
      stop = true;
    };
  }, []);

  function signIn() {
    const { client, scopes } = clientRef.current || {};
    if (!client) return;
    client.loginRedirect({ scopes });
  }

  function signOut() {
    const client = clientRef.current?.client;
    setSession({ ready: true, user: null, problem: "", role: "" });
    if (!client) return;
    const account = client.getActiveAccount() || client.getAllAccounts()[0];
    client.logoutRedirect({
      account,
      postLogoutRedirectUri: `${window.location.origin}/`,
    });
  }

  return {
    user: session.user,
    ready: session.ready,
    problem: session.problem,
    role: session.role,
    signIn,
    signOut,
  };
}

async function readRole(user) {
  const response = await fetch("/me", { headers: await authHeaders(user) });
  if (!response.ok) return "";
  const body = await response.json();
  return body.role || "";
}

export async function openClient({ createClient = (options) => new PublicClientApplication(options), origin = window.location.origin } = {}) {
  const response = await fetch("/sign-in/config");
  if (!response.ok) return { client: null, user: null, problem: "" };
  const body = await response.json();
  const scopes = [body.api_scope];
  const redirectUri = `${origin}/`;
  const client = createClient({
    auth: {
      clientId: body.client_id,
      authority: body.authority,
      knownAuthorities: [new URL(body.authority).host],
      redirectUri,
      postLogoutRedirectUri: redirectUri,
    },
    cache: { cacheLocation: "sessionStorage" },
  });
  await client.initialize();
  let result = null;
  try {
    result = await client.handleRedirectPromise();
  } catch (error) {
    return { client, scopes, user: null, problem: failureText(error) };
  }
  const account = result?.account || client.getAllAccounts()[0] || null;
  if (!account) return { client, scopes, user: null, problem: result ? "Sign-in returned no account." : "" };
  client.setActiveAccount(account);
  try {
    const signedIn = result?.accessToken ? result : await client.acquireTokenSilent({ scopes, account });
    if (!signedIn.accessToken) return { client, scopes, user: null, problem: "Sign-in returned no API access token." };
  } catch (error) {
    return { client, scopes, user: null, problem: failureText(error) };
  }
  const email = emailFromClaims(account.idTokenClaims) || account.username;
  const accessToken = async (onInteractionRequired) => {
    try {
      return (await client.acquireTokenSilent({ scopes, account })).accessToken;
    } catch (error) {
      if (error instanceof InteractionRequiredAuthError) onInteractionRequired?.();
      return "";
    }
  };
  return { client, scopes, user: { email, accessToken }, problem: "" };
}

function failureText(error) {
  const code = error?.errorCode || error?.name || "error";
  const message = error?.errorMessage || error?.message || "";
  return `${code}: ${message}`.slice(0, 300);
}

function emailFromClaims(claims) {
  if (!claims || typeof claims !== "object") return "";
  return address(claims.email) || address(claims.emails);
}

function address(value) {
  if (typeof value === "string" && value) return value;
  if (Array.isArray(value)) {
    const found = value.find((item) => typeof item === "string" && item);
    return found || "";
  }
  return "";
}
