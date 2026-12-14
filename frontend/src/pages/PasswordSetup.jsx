import { useActionState } from 'react';

import Notice from '../components/Notice.jsx';
import apiClient from '../services/apiClient.js';

export default function PasswordSetup({ token, onComplete }) {
  const [error, submit, pending] = useActionState(async (previous, formData) => {
    try {
      await apiClient('/auth/password-setup', {
        method: 'POST',
        body: { token, password: formData.get('password') },
      });
      onComplete();
      return null;
    } catch (failure) {
      return failure;
    }
  }, null);
  const invalid = !token || error?.status === 400 || error?.fields?.token;
  const passwordError = error?.fields?.password;
  let message = error?.message;
  if (invalid) {
    message = 'This setup link is invalid or expired. Ask your administrator for a new link.';
  } else if (error?.uncertain) {
    message = 'Could not confirm setup. Try signing in first, or ask your administrator for help.';
  }

  return (
    <section className="portal-card portal-auth" aria-labelledby="setup-title">
      <header className="portal-hero">
        <p className="portal-eyebrow">Account setup</p>
        <h1 id="setup-title">Set your password</h1>
      </header>
      <form className="portal-form" action={submit} aria-busy={pending}>
        {message && <Notice tone="error">{message}</Notice>}
        {!invalid && !error?.uncertain && (
          <fieldset disabled={pending}>
            <label htmlFor="setup-password">New password</label>
            <p className="portal-hint" id="setup-password-hint">Use at least 12 characters.</p>
            <input
              id="setup-password"
              name="password"
              type="password"
              autoComplete="new-password"
              minLength={12}
              maxLength={256}
              required
              aria-invalid={passwordError ? true : undefined}
              aria-describedby={passwordError
                ? 'setup-password-hint setup-password-error' : 'setup-password-hint'}
            />
            {passwordError && <p id="setup-password-error">{passwordError}</p>}
            <button className="portal-primary" type="submit">
              {pending ? 'Setting password…' : 'Set password'}
            </button>
          </fieldset>
        )}
        <a href="/sign-in">Back to sign in</a>
      </form>
    </section>
  );
}
