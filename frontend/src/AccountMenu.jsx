import { useState } from "react";

export function AccountMenu({ email, problem, onSignIn, onSignOut }) {
  const [open, setOpen] = useState(false);
  if (!email) {
    return (
      <div className="account-control">
        <button type="button" className="account-sign-in" onClick={onSignIn}>
          Sign in
        </button>
        {problem ? <p className="error">{problem}</p> : null}
      </div>
    );
  }
  return (
    <div className="account-control">
      <button
        type="button"
        className="account-email"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {email}
      </button>
      {open ? (
        <div className="account-menu">
          <button type="button" className="account-sign-out" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      ) : null}
    </div>
  );
}
