import { useActionState } from 'react';

import Notice from '../components/Notice.jsx';
import apiClient from '../services/apiClient.js';

export default function SignIn({ onSignedIn, feedback }) {
  const [error, signIn, pending] = useActionState(async (previous, formData) => {
    try {
      const session = await apiClient('/auth/sign-in', {
        method: 'POST',
        body: { identifier: formData.get('identifier'), password: formData.get('password') },
      });
      onSignedIn(session);
      return null;
    } catch (failure) {
      return failure;
    }
  }, null);
  const fields = error?.fields ?? {};

  return (
    <section className="portal-card portal-auth" aria-labelledby="signin-title">
      <header className="portal-hero">
        <p className="portal-eyebrow">Zepplin Leave Portal</p>
        <h1 id="signin-title">Sign in</h1>
        <p>Enter your portal credentials to continue.</p>
      </header>
      <form className="portal-form" action={signIn} aria-busy={pending}>
        {feedback && !error && <Notice tone={feedback.tone}>{feedback.message}</Notice>}
        {error && <Notice tone="error">{error.message}</Notice>}
        <fieldset disabled={pending}>
          <label htmlFor="signin-identifier">Identifier</label>
          <input
            id="signin-identifier"
            name="identifier"
            autoComplete="username"
            maxLength={128}
            required
            aria-invalid={fields.identifier ? true : undefined}
            aria-describedby={fields.identifier ? 'signin-identifier-error' : undefined}
          />
          {fields.identifier && <p id="signin-identifier-error">{fields.identifier}</p>}
          <label htmlFor="signin-password">Password</label>
          <input
            id="signin-password"
            name="password"
            type="password"
            autoComplete="current-password"
            maxLength={256}
            required
            aria-invalid={fields.password ? true : undefined}
            aria-describedby={fields.password ? 'signin-password-error' : undefined}
          />
          {fields.password && <p id="signin-password-error">{fields.password}</p>}
          <button className="portal-primary" type="submit">
            {pending ? 'Signing in…' : 'Sign in'}
          </button>
        </fieldset>
      </form>
    </section>
  );
}
