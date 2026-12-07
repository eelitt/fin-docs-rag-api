import { PublicClientApplication } from "@azure/msal-browser";
import { useEffect, useRef, useState } from "react";

const SCOPES = ["openid", "email"];

let opening;

export function authHeaders(user) {
  if (!user?.token) return {};
  return { Authorization: `Bearer ${user.token}` };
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
        clientRef.current = opened.client;
        let role = "";
        if (opened.user) {
          try {
            role = await readRole(opened.user);
          } catch {
            role = "";
          }
        }
        if (!stop) setSession({ ready: true, user: opened.user, problem: opened.problem || "", role });
      })
      .catch((error) => {
        if (!stop) setSession({ ready: true, user: null, problem: failureText(error), role: "" });
      });
    return () => {
      stop = true;
    };
  }, []);

  function signIn() {
    const client = clientRef.current;
    if (!client) return;
    client.loginRedirect({ scopes: SCOPES });
  }

  function signOut() {
    const client = clientRef.current;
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
  const response = await fetch("/me", { headers: authHeaders(user) });
  if (!response.ok) return "";
  const body = await response.json();
  return body.role || "";
}

async function openClient() {
  const response = await fetch("/sign-in/config");
  if (!response.ok) return { client: null, user: null, problem: "" };
  const body = await response.json();
  const redirectUri = `${window.location.origin}/`;
  const client = new PublicClientApplication({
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
    return { client, user: null, problem: failureText(error) };
  }
  const account = result?.account || client.getAllAccounts()[0] || null;
  if (!account) return { client, user: null, problem: result ? "Sign-in returned no account." : "" };
  client.setActiveAccount(account);
  let token = result?.idToken || "";
  let claims = result?.idTokenClaims;
  if (!token) {
    try {
      const silent = await client.acquireTokenSilent({ scopes: SCOPES, account });
      token = silent.idToken;
      claims = silent.idTokenClaims;
    } catch (error) {
      return { client, user: null, problem: failureText(error) };
    }
  }
  claims = readClaims(token, claims);
  const email = emailFromClaims(claims);
  if (!token || !email) {
    const names = claims && typeof claims === "object" ? Object.keys(claims).join(", ") : "none";
    return { client, user: null, problem: `The token has no email. Claims: ${names}` };
  }
  return { client, user: { email, token }, problem: "" };
}

function failureText(error) {
  const code = error?.errorCode || error?.name || "error";
  const message = error?.errorMessage || error?.message || "";
  return `${code}: ${message}`.slice(0, 300);
}

function readClaims(token, claims) {
  if (claims && typeof claims === "object") return claims;
  const part = String(token || "").split(".")[1];
  if (!part) return null;
  try {
    const padded = part.replace(/-/g, "+").replace(/_/g, "/");
    return JSON.parse(atob(padded));
  } catch {
    return null;
  }
}

function emailFromClaims(claims) {
  if (!claims || typeof claims !== "object") return "";
  const email = address(claims.email) || address(claims.emails);
  if (email) return email;
  if (typeof claims.preferred_username === "string" && claims.preferred_username.includes("@")) {
    return claims.preferred_username;
  }
  return "";
}

function address(value) {
  if (typeof value === "string" && value) return value;
  if (Array.isArray(value)) {
    const found = value.find((item) => typeof item === "string" && item);
    return found || "";
  }
  return "";
}
