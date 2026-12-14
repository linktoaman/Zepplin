import { useActionState, useEffect, useRef, useState } from 'react';

import ConfirmDialog from '../../components/ConfirmDialog.jsx';
import Notice from '../../components/Notice.jsx';
import StatusTag from '../../components/requests/StatusTag.jsx';
import { adminQueuePath, adminRequestPath, recordDecision } from '../../services/adminLeaveApi.js';
import { formatLeaveDates, useLeaveResource } from '../../services/leaveApi.js';

function OverlapAdvisory({ matches }) {
  return (
    <section className="portal-card portal-section admin-overlap" aria-labelledby="overlap-title">
      <h2 id="overlap-title">Overlapping leave advisory</h2>
      <p>These requests share leave dates with this request. You can still record a decision.</p>
      <ul className="admin-overlap-list">
        {matches.map((match) => (
          <li key={match.id}>
            <strong>{match.leave_type.label}</strong>
            <span>{formatLeaveDates(match.start_date, match.end_date)}</span>
            <StatusTag status={match.status} />
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function ReviewRequest({
  id, csrfToken, onFollow, onSessionLoss, reconcileQueue, invalidateQueue,
}) {
  const { record: request, error, retry, update } = useLeaveResource(
    adminRequestPath(id), onSessionLoss,
  );
  const [decision, setDecision] = useState(null);
  const [reconciling, setReconciling] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const write = useRef(null);
  const notice = useRef(null);

  useEffect(() => () => write.current?.abort(), []);

  useEffect(() => {
    if (feedback || reconciling) {
      notice.current?.focus();
    }
  }, [feedback, reconciling, request, error]);

  async function confirmDecision() {
    if (write.current || !decision || request?.status !== 'Pending') {
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    write.current = controller;
    setFeedback(null);
    setReconciling(null);

    try {
      const updated = await recordDecision(id, decision, { csrfToken, signal, onSessionLoss });
      if (!signal.aborted) {
        invalidateQueue();
        update(updated);
        setFeedback({
          tone: 'success',
          message: `Request ${updated.status.toLowerCase()}. The outcome is visible to the employee.`,
        });
      }
    } catch (failure) {
      if (!signal.aborted) {
        if (failure.status === 409 || failure.status === 404 || failure.uncertain) {
          setReconciling({ uncertain: failure.uncertain });
          retry();
          reconcileQueue();
        } else if (failure.status !== 401) {
          setFeedback({ tone: 'error', message: failure.message });
        }
      }
    } finally {
      write.current = null;
      if (!signal.aborted) {
        setDecision(null);
      }
    }
  }

  const [, decisionAction, busy] = useActionState(confirmDecision, null);

  const dates = request && formatLeaveDates(request.start_date, request.end_date);
  const pending = request?.status === 'Pending';
  const confirmationTitle = decision === 'Approved' ? 'Approve request' : 'Decline request';

  return (
    <>
      <a className="request-back" href={adminQueuePath} onClick={onFollow}>
        <span aria-hidden="true">← </span>Back to pending queue
      </a>
      <header className="portal-hero portal-page-hero">
        <p className="portal-eyebrow">Administrator review</p>
        <h1>Review request</h1>
        {request && (
          <div className="request-reference"><p>{request.id}</p><StatusTag status={request.status} /></div>
        )}
      </header>
      {!request && !error && (
        <Notice ref={notice}>
          {reconciling ? 'Checking the latest request status…' : 'Loading request…'}
        </Notice>
      )}
      {error?.status === 404 && <Notice tone="error" ref={notice}>Request unavailable.</Notice>}
      {error && error.status !== 404 && (
        <Notice tone="error" ref={notice}>
          Could not load the request. <button type="button" onClick={retry}>Retry</button>
        </Notice>
      )}
      {request && reconciling && (
        <Notice ref={notice}>
          {reconciling.uncertain ? 'Could not confirm your decision.' : 'Your decision was not recorded.'}
          {' '}The latest request status is {request.status}.
        </Notice>
      )}
      {feedback && <Notice tone={feedback.tone} ref={notice}>{feedback.message}</Notice>}
      {request && (
        <section className="portal-card portal-section" aria-labelledby="leave-details-title">
          <h2 id="leave-details-title">Leave details</h2>
          <dl className="request-facts">
            <div><dt>Employee</dt><dd>{request.employee.display_name}</dd></div>
            <div><dt>Leave type</dt><dd>{request.leave_type.label}</dd></div>
            <div><dt>Leave dates (inclusive)</dt><dd>{dates}</dd></div>
            {request.source === 'legacy' && (
              <div><dt>Source</dt><dd>Carried forward from the previous tracker.</dd></div>
            )}
            <div className="request-note">
              <dt>Note</dt><dd>{request.note || 'No note provided.'}</dd>
            </div>
          </dl>
        </section>
      )}
      {pending && request.has_overlap && request.overlaps?.length > 0 && (
        <OverlapAdvisory matches={request.overlaps} />
      )}
      {pending && (
        <section className="portal-card portal-section" aria-labelledby="decision-title">
          <h2 id="decision-title">Record a decision</h2>
          <p>
            Check eligibility and leave balances in your existing records before deciding.
            Recording a decision does not update leave balances.
          </p>
          <div className="portal-actions">
            <button type="button" className="portal-primary" disabled={busy}
              onClick={() => setDecision('Approved')}>
              Approve request
            </button>
            <button type="button" disabled={busy} onClick={() => setDecision('Declined')}>
              Decline request
            </button>
          </div>
        </section>
      )}
      {pending && decision && (
        <ConfirmDialog title={confirmationTitle} action={decisionAction} pending={busy}
          onCancel={() => setDecision(null)}>
          {request.employee.display_name} · {request.leave_type.label} · {dates}.
          {' '}The employee will see the status as {decision}.
        </ConfirmDialog>
      )}
    </>
  );
}
