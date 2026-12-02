import { useState } from "react";

export const TEST_USER = { subject: "user-a", email: "a@example.com" };
const USER_KEY = "fin-docs-user";

export function readUser() {
  try {
    const raw = window.sessionStorage.getItem(USER_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed?.subject || !parsed?.email) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function authHeaders(user) {
  if (!user) return {};
  return { "x-subject": user.subject, "x-email": user.email };
}

export function useSession() {
  const [user, setUser] = useState(() => readUser());

  function signIn() {
    window.sessionStorage.setItem(USER_KEY, JSON.stringify(TEST_USER));
    setUser(TEST_USER);
  }

  function signOut() {
    window.sessionStorage.removeItem(USER_KEY);
    setUser(null);
  }

  return { user, signIn, signOut };
}
