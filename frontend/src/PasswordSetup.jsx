import { useActionState } from 'react';

export default function PasswordSetup({ token }) {
  const [result, submit, pending] = useActionState(async (previousResult, formData) => {
    if (previousResult.complete) {
      return previousResult;
    }

    try {
      const response = await fetch('/api/v1/auth/password-setup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, password: formData.get('password') }),
        cache: 'no-store',
        redirect: 'error',
      });
      if (response.status === 204) {
        return { complete: true, message: 'Password set. You can now sign in separately.' };
      }
      if (response.status === 400) {
        return { complete: false, message: 'This setup link is invalid or expired.' };
      }
      if (response.status === 429) {
        return { complete: false, message: 'Too many attempts. Wait before trying again.' };
      }
    } catch {
      return { complete: false, message: 'Could not confirm setup. Try signing in first.' };
    }
    return { complete: false, message: 'Could not set the password.' };
  }, { complete: false, message: '' });

  return (
    <main>
      <h1>Set your password</h1>
      {token ? (
        <>
          {!result.complete && (
            <form action={submit}>
              <label>
                New password (at least 12 characters)
                <input
                  name="password"
                  type="password"
                  autoComplete="new-password"
                  minLength={12}
                  maxLength={256}
                  required
                />
              </label>
              <button type="submit" disabled={pending}>
                {pending ? 'Setting password…' : 'Set password'}
              </button>
            </form>
          )}
          {result.message && <p role="status">{result.message}</p>}
        </>
      ) : (
        <p>Open the setup link provided by your administrator.</p>
      )}
    </main>
  );
}
