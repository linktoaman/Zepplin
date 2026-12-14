import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import Notice from '../../components/Notice.jsx';
import { submitRequest, useLeaveResource } from '../../services/leaveApi.js';

const fields = ['leave_type_id', 'start_date', 'end_date', 'note'];

function validate(values) {
  const errors = {};
  if (!values.leave_type_id) {
    errors.leave_type_id = 'Select a leave type.';
  }
  if (!values.start_date) {
    errors.start_date = 'Enter a start date.';
  }
  if (!values.end_date) {
    errors.end_date = 'Enter an end date.';
  } else if (values.start_date && values.end_date < values.start_date) {
    errors.end_date = 'End date must be on or after start date.';
  }
  return errors;
}

function LeaveField({ name, label, error, hint, children }) {
  return (
    <div className="portal-field">
      <label htmlFor={`leave-${name}`}>{label}</label>
      {children}
      {hint && <p className="portal-hint" id={`leave-${name}-hint`}>{hint}</p>}
      {error && <p className="request-field-error" id={`leave-${name}-error`}>{error}</p>}
    </div>
  );
}

export default function ApplyForLeave({ csrfToken, onFollow, onSessionLoss, onSubmitted }) {
  const { record: types, error: catalogError, retry } = useLeaveResource('/leave-types', onSessionLoss);
  const [values, setValues] = useState({ leave_type_id: '', start_date: '', end_date: '', note: '' });
  const [errors, setErrors] = useState({});
  const [failure, setFailure] = useState(null);
  const [busy, setBusy] = useState(false);
  const write = useRef(null);
  const form = useRef(null);

  useEffect(() => () => write.current?.abort(), []);

  useLayoutEffect(() => {
    const firstInvalid = fields.find((name) => errors[name]);
    if (firstInvalid) {
      form.current?.elements.namedItem(firstInvalid)?.focus();
    }
  }, [errors]);

  function fieldProps(name, hasHint = false) {
    const id = `leave-${name}`;
    const describedBy = [hasHint && `${id}-hint`, errors[name] && `${id}-error`].filter(Boolean);
    return {
      id, name, value: values[name],
      'aria-invalid': errors[name] ? true : undefined,
      'aria-describedby': describedBy.join(' ') || undefined,
      onChange: (event) => {
        const { value } = event.target;
        setValues((previous) => ({ ...previous, [name]: value }));
      },
    };
  }

  async function submit(event) {
    event.preventDefault();
    if (write.current || failure?.uncertain || !types?.length) {
      return;
    }
    const invalid = validate(values);
    setErrors(invalid);
    setFailure(null);
    if (Object.keys(invalid).length) {
      return;
    }

    const controller = new AbortController();
    write.current = controller;
    setBusy(true);
    const { signal } = controller;
    try {
      await submitRequest({ ...values, note: values.note.trim() || null }, {
        csrfToken, onSessionLoss, signal,
      });
      if (!signal.aborted) {
        onSubmitted();
      }
    } catch (error) {
      if (!signal.aborted) {
        if (error.status === 422 && fields.some((name) => error.fields[name])) {
          setErrors(error.fields);
        } else {
          setFailure(error);
        }
      }
    } finally {
      write.current = null;
      if (!signal.aborted) {
        setBusy(false);
      }
    }
  }

  const errorNames = fields.filter((name) => errors[name]);

  return (
    <>
      <a className="request-back" href="/requests" onClick={onFollow}>
        <span aria-hidden="true">← </span>Back to my requests
      </a>
      <header className="portal-hero portal-page-hero">
        <p className="portal-eyebrow">Leave management</p>
        <h1>Apply for leave</h1>
        <p>Request one full day or a continuous range of full days.</p>
      </header>
      <section className="portal-card portal-section request-application" aria-label="Leave application">
        {catalogError && (
          <Notice tone="error">
            Could not load leave types. <button type="button" onClick={retry}>Try again</button>
          </Notice>
        )}
        {!catalogError && !types && <Notice>Loading leave types…</Notice>}
        {types?.length === 0 && <Notice>No leave types are currently available.</Notice>}
        {errorNames.length > 0 && (
          <Notice tone="error">
            <strong>Check your request</strong>
            <ul className="request-error-list">
              {errorNames.map((name) => (
                <li key={name}><a href={`#leave-${name}`}>{errors[name]}</a></li>
              ))}
            </ul>
          </Notice>
        )}
        {failure?.uncertain && (
          <Notice tone="error">
            We couldn’t confirm whether your request was submitted. Refresh{' '}
            <a href="/requests" onClick={onFollow}>My requests</a> before attempting another submission.
          </Notice>
        )}
        {failure && !failure.uncertain && <Notice tone="error">{failure.message}</Notice>}
        <form ref={form} className="portal-form" noValidate onSubmit={submit} aria-busy={busy}>
          <fieldset disabled={busy} aria-label="Request details">
            <LeaveField name="leave_type_id" label="Leave type" error={errors.leave_type_id}>
              <select {...fieldProps('leave_type_id')} required disabled={!types?.length}>
                <option value="" disabled>Select a leave type</option>
                {types?.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
              </select>
            </LeaveField>
            <div className="request-date-fields">
              <LeaveField name="start_date" label="Start date" error={errors.start_date}>
                <input type="date" {...fieldProps('start_date')} required />
              </LeaveField>
              <LeaveField name="end_date" label="End date" error={errors.end_date}>
                <input type="date" {...fieldProps('end_date')} required />
              </LeaveField>
            </div>
            <p className="portal-hint">For a single full day, enter the same start and end date.</p>
            <LeaveField name="note" label="Note (optional)" error={errors.note}
              hint="Your note is visible to the administrator reviewing this request.">
              <textarea {...fieldProps('note', true)} rows={4} />
            </LeaveField>
          </fieldset>
          <div className="portal-actions">
            <button className="portal-primary" type="submit"
              disabled={busy || failure?.uncertain || !types?.length}>
              {busy ? 'Submitting…' : 'Submit request'}
            </button>
            <a href="/requests" onClick={onFollow} className="request-button">Cancel</a>
          </div>
        </form>
      </section>
    </>
  );
}
