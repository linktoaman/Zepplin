import { useEffect, useRef, useState } from 'react';

import ConfirmDialog from '../../components/ConfirmDialog.jsx';
import Notice from '../../components/Notice.jsx';
import StatusTag from '../../components/requests/StatusTag.jsx';
import {
  formatLeaveDates, requestPath, useLeaveResource, withdrawRequest,
} from '../../services/leaveApi.js';

export default function RequestDetail({ id, csrfToken, onFollow, onSessionLoss }) {
  const { record: request, error, retry, update } = useLeaveResource(requestPath(id), onSessionLoss);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reconciling, setReconciling] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const write = useRef(null);
  const feedbackRef = useRef(null);

  useEffect(() => () => write.current?.abort(), []);

  useEffect(() => {
    if (feedback || reconciling) {
      feedbackRef.current?.focus();
    }
  }, [feedback, reconciling, request, error]);

  async function confirmWithdrawal() {
    if (write.current || request?.status !== 'Pending') {
      return;
    }

    const controller = new AbortController();
    write.current = controller;
    setBusy(true);
    setFeedback(null);
    setReconciling(null);
    const { signal } = controller;
    try {
      const withdrawn = await withdrawRequest(id, { csrfToken, onSessionLoss, signal });
      if (!signal.aborted) {
        update(withdrawn);
        setFeedback({ tone: 'success', message: 'Request withdrawn.' });
      }
    } catch (failure) {
      if (!signal.aborted) {
        if (failure.status === 409 || failure.status === 404 || failure.uncertain) {
          setReconciling(failure.uncertain ? 'uncertain' : 'stale');
          retry();
        } else {
          setFeedback({ tone: 'error', message: failure.message });
        }
      }
    } finally {
      write.current = null;
      if (!signal.aborted) {
        setBusy(false);
        setConfirming(false);
      }
    }
  }

  const unavailable = error?.status === 404;
  const dates = request && formatLeaveDates(request.start_date, request.end_date);
  const pending = request?.status === 'Pending';

  return (
    <>
      <a className="request-back" href="/requests" onClick={onFollow}>
        <span aria-hidden="true">← </span>Back to my requests
      </a>
      <header className="portal-hero portal-page-hero">
        <p className="portal-eyebrow">Leave management</p>
        <h1>Request details</h1>
        {request && (
          <div className="request-reference"><p>{request.id}</p><StatusTag status={request.status} /></div>
        )}
      </header>
      {!request && !error && (
        <Notice ref={feedbackRef}>{reconciling ? 'Checking the latest status…' : 'Loading request…'}</Notice>
      )}
      {unavailable && (
        <Notice tone="error" ref={feedbackRef}>
          Request unavailable. It may not exist or may no longer be accessible.{' '}
          <a href="/requests" onClick={onFollow}>Return to My requests</a>.
        </Notice>
      )}
      {error && !unavailable && (
        <Notice tone="error" ref={feedbackRef}>
          {reconciling ? 'Could not refresh the request after the withdrawal attempt.' : 'Could not load the request.'}{' '}
          <button type="button" onClick={retry}>Try again</button>
        </Notice>
      )}
      {request && reconciling && (
        <Notice ref={feedbackRef}>
          {reconciling === 'uncertain' ? 'We couldn’t confirm the withdrawal.' : 'The withdrawal did not go through.'}{' '}
          Current status: {request.status}.{pending && ' You can try withdrawing again.'}
        </Notice>
      )}
      {feedback && <Notice tone={feedback.tone} ref={feedbackRef}>{feedback.message}</Notice>}
      {request && (
        <section className="portal-card portal-section" aria-labelledby="leave-details-title">
          <h2 id="leave-details-title">Leave details</h2>
          <dl className="request-facts">
            <div><dt>Leave type</dt><dd>{request.leave_type.label}</dd></div>
            <div><dt>Leave dates (inclusive)</dt><dd>{dates}</dd></div>
            <div className="request-note"><dt>Note</dt><dd>{request.note?.trim() ? request.note : 'No note provided.'}</dd></div>
            {request.source === 'legacy' && (
              <div><dt>Source</dt><dd>Carried forward from the previous tracker.</dd></div>
            )}
          </dl>
        </section>
      )}
      {pending && (
        <section className="portal-card portal-section request-correction">
          <h2>Need to make a correction?</h2>
          <p>Withdraw this pending request, then apply again with the correct details.</p>
          <button type="button" onClick={() => setConfirming(true)}>Withdraw request</button>
        </section>
      )}
      {request?.status === 'Withdrawn' && (
        <div className="portal-actions">
          <a className="portal-primary request-button" href="/requests/new" onClick={onFollow}>
            Apply for leave
          </a>
        </div>
      )}
      {confirming && pending && (
        <ConfirmDialog title="Withdraw request?" action={() => { void confirmWithdrawal(); }} pending={busy}
          onCancel={() => setConfirming(false)}>
          {request.leave_type.label} for {dates}. This request will stay in your history as Withdrawn.
        </ConfirmDialog>
      )}
    </>
  );
}
