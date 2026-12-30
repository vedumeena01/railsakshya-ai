import { useState } from 'react';

/** Shown when the backend asks for an access token. The token stays in this browser tab only. */
export function SignIn({ onSignIn }: { onSignIn: (token: string) => void }) {
  const [token, setToken] = useState('');
  return (
    <form
      className="rounded-lg border border-border-hairline bg-surface p-5"
      onSubmit={(e) => {
        e.preventDefault();
        onSignIn(token.trim());
      }}
    >
      <h2 className="text-sm font-semibold text-ink">Sign in</h2>
      <p className="mt-1 text-xs text-ink-secondary">Enter the access token you were given. Your reviews will carry the name that belongs to it.</p>
      <div className="mt-3 flex flex-wrap items-end gap-2">
        <label className="text-xs font-medium text-ink-secondary">
          Access token
          <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} className="mt-1 block w-72 rounded-md border border-border-hairline bg-surface px-2.5 py-1.5 text-xs text-ink" />
        </label>
        <button type="submit" disabled={!token.trim()} className="rounded-md bg-teal-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50">
          Sign in
        </button>
      </div>
    </form>
  );
}
