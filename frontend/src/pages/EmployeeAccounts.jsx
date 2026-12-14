import { useActionState, useEffect, useRef, useState } from 'react';

import ConfirmDialog from '../components/ConfirmDialog.jsx';
import Notice from '../components/Notice.jsx';
import apiClient from '../services/apiClient.js';

const emptyEmployee = { employee_identifier: '', display_name: '' };
const endpoints = '/admin/accounts';
const createFields = [
  ['employee_identifier', 'Employee identifier'],
  ['display_name', 'Display name'],
];

export default function EmployeeAccounts({ csrfToken, onSessionLoss }) {
  const [readVersion, setReadVersion] = useState(0);
  const [list, setList] = useState(null);
  const [employee, setEmployee] = useState(emptyEmployee);
  const [confirmation, setConfirmation] = useState(null);
  const [link, setLink] = useState(null);
  const invokingButton = useRef(null);
  const feedbackRef = useRef(null);
  const listTitle = useRef(null);
  const writeRequest = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    apiClient(endpoints, { signal, onSessionLoss }).then((accounts) => {
      if (!signal.aborted) {
        setList({ version: readVersion, accounts });
      }
    }).catch(() => {
      if (!signal.aborted) {
        setList({ version: readVersion, error: true });
      }
    });
    return () => controller.abort();
  }, [readVersion, onSessionLoss]);

  useEffect(() => () => writeRequest.current?.abort(), []);

  const [result, submit, pending] = useActionState(async (previous) => {
    if (previous?.needsRefresh && previous.version === readVersion) {
      return previous;
    }
    const controller = new AbortController();
    writeRequest.current = controller;
    const { type, account } = confirmation ?? { type: 'create' };
    const path = account ? `${endpoints}/${encodeURIComponent(account.id)}/${type}` : endpoints;

    try {
      const response = await apiClient(path, {
        method: 'POST', csrfToken, onSessionLoss, signal: controller.signal,
        body: type === 'create' ? employee : undefined,
      });
      setList((current) => ({
        ...current,
        accounts: account
          ? current.accounts.map((item) => (item.id === account.id ? response.account : item))
          : [...current.accounts, response.account],
      }));
      if (response.setup_url) {
        setLink({ url: response.setup_url, name: response.account.display_name });
      }
      if (type === 'create') {
        setEmployee(emptyEmployee);
      }
      return { message: `${response.account.display_name}: account ${{
        create: 'created', reset: 'reset', disable: 'disabled',
      }[type]}.` };
    } catch (error) {
      return {
        error, type, version: readVersion,
        needsRefresh: error.uncertain || error.status === 404 || error.status === 409,
      };
    } finally {
      writeRequest.current = null;
      invokingButton.current = null;
      setConfirmation(null);
    }
  }, null);

  useEffect(() => {
    if (result) {
      feedbackRef.current?.focus();
    }
  }, [result]);

  const loading = list?.version !== readVersion;
  const needsRefresh = result?.needsRefresh && result.version === readVersion;
  const blocked = pending || loading || Boolean(list?.error || needsRefresh || link);
  const fields = result?.type === 'create' ? result.error.fields : {};
  let actionError = result?.error?.message;
  if (result?.error?.uncertain) {
    actionError = needsRefresh
      ? 'The change may have gone through. Refresh accounts before taking another action.'
      : 'Review the refreshed account list. If a link was lost, deliberately reset that account.';
  }

  function confirm(type, account, trigger) {
    invokingButton.current = trigger;
    setConfirmation({ type, account });
  }

  function cancelConfirmation() {
    setConfirmation(null);
    invokingButton.current?.focus();
    invokingButton.current = null;
  }

  function hideLink() {
    setLink(null);
    listTitle.current?.focus();
  }

  return (
    <>
      <header className="portal-hero portal-page-hero">
        <p className="portal-eyebrow">Administration</p>
        <h1>Employee accounts</h1>
        <p>Provision employee access and deliver setup links privately.</p>
      </header>
      {actionError && <Notice tone="error" ref={feedbackRef}>{actionError}</Notice>}
      {result?.message && !link && (
        <Notice tone="success" ref={feedbackRef}>{result.message}</Notice>
      )}
      {link && (
        <Notice tone="success" ref={feedbackRef}>
          <strong>{result?.message}</strong>
          <div className="portal-form">
            <label htmlFor="private-setup-link">One-time setup link for {link.name}</label>
            <p id="private-setup-hint" className="portal-hint">
              Copy it for private delivery. This link isn’t shown again after you hide it or leave.
            </p>
            <input id="private-setup-link" value={link.url} readOnly
              aria-describedby="private-setup-hint" autoComplete="off" />
            <button type="button" onClick={hideLink}>Hide setup link</button>
          </div>
        </Notice>
      )}
      <section className="portal-card portal-section" aria-labelledby="create-account-title">
        <h2 id="create-account-title">Create employee account</h2>
        <form className="portal-form" action={submit} aria-busy={pending && !confirmation}>
          <fieldset disabled={blocked}>
            {createFields.map(([name, label]) => (
              <div className="portal-field" key={name}>
                <label htmlFor={name}>{label}</label>
                <input
                  id={name}
                  name={name}
                  required
                  maxLength={128}
                  value={employee[name]}
                  onChange={(event) => setEmployee({ ...employee, [name]: event.target.value })}
                  aria-invalid={fields[name] ? true : undefined}
                  aria-describedby={fields[name] ? `${name}-error` : undefined}
                />
                {fields[name] && <p id={`${name}-error`}>{fields[name]}</p>}
              </div>
            ))}
            <button type="submit" className="portal-primary">
              {pending && !confirmation ? 'Creating…' : 'Create account'}
            </button>
          </fieldset>
        </form>
      </section>
      <section className="portal-card portal-section" aria-labelledby="accounts-title"
        aria-busy={loading}>
        <div className="portal-section-heading">
          <h2 id="accounts-title" ref={listTitle} tabIndex={-1}>Existing accounts</h2>
          <button type="button" disabled={loading || pending || Boolean(link)}
            onClick={() => setReadVersion((version) => version + 1)}>
            {list?.error ? 'Retry loading accounts' : 'Refresh accounts'}
          </button>
        </div>
        {loading && <Notice>Loading employee accounts…</Notice>}
        {!loading && list.error && (
          <Notice tone="error">Could not load employee accounts. Retry loading the list.</Notice>
        )}
        {!loading && list.accounts?.length === 0 && <p>No employee accounts yet.</p>}
        {!loading && list.accounts?.length > 0 && (
          <ul className="portal-account-list">
            {list.accounts.map((account) => (
              <li key={account.id}>
                <div className="portal-account-name">
                  <strong>{account.display_name}</strong>
                  <span>{account.employee_identifier}</span>
                </div>
                <span className={`portal-badge portal-badge--${account.active ? 'active' : 'disabled'}`}>
                  {account.active ? 'Enabled' : 'Disabled'}
                </span>
                {account.active && (
                  <div className="portal-actions">
                    <button type="button" aria-label={`Reset password for ${account.display_name}`}
                      disabled={blocked}
                      onClick={(event) => confirm('reset', account, event.currentTarget)}>
                      Reset password
                    </button>
                    <button type="button" aria-label={`Disable ${account.display_name}`}
                      disabled={blocked}
                      onClick={(event) => confirm('disable', account, event.currentTarget)}>
                      Disable
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
      {confirmation && (
        <ConfirmDialog
          title={confirmation.type === 'reset' ? 'Reset employee password?' : 'Disable employee?'}
          action={submit}
          pending={pending}
          onCancel={cancelConfirmation}
        >
          {confirmation.type === 'reset'
            ? `Reset ${confirmation.account.display_name}’s password? This revokes sessions and older setup links and issues a replacement link.`
            : `Disable ${confirmation.account.display_name}’s account? This revokes access and any outstanding setup link.`}
        </ConfirmDialog>
      )}
    </>
  );
}
