import Notice from '../../components/Notice.jsx';
import RequestTable from '../../components/requests/RequestTable.jsx';
import { useLeaveResource } from '../../services/leaveApi.js';

export default function MyRequests({ submitted, onFollow, onSessionLoss }) {
  const { record: requests, error, retry } = useLeaveResource('/requests', onSessionLoss);

  return (
    <>
      <header className="portal-hero portal-page-hero request-history-hero">
        <span className="portal-brand-icon request-hero-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65">
            <rect x="3" y="5" width="18" height="16" rx="3" />
            <path d="M7 3v5m10-5v5M3 11h18m-12 5 2 2 4-4" />
          </svg>
        </span>
        <div className="request-hero-copy">
          <p className="portal-eyebrow">Leave management</p>
          <h1>My requests</h1>
          <p>Apply for leave and track the status of your requests.</p>
        </div>
        <a href="/requests/new" className="portal-primary request-button" onClick={onFollow}>
          Apply for leave
        </a>
      </header>
      {submitted && <Notice tone="success">Request submitted. It is now pending review.</Notice>}
      <section className="portal-card portal-section request-history" aria-labelledby="request-history-title">
        <div className="portal-section-heading">
          <h2 id="request-history-title">Request history</h2>
          {requests && (
            <span className="portal-badge">
              {requests.length} {requests.length === 1 ? 'request' : 'requests'}
            </span>
          )}
        </div>
        {error && (
          <Notice tone="error">
            Could not load your requests. <button type="button" onClick={retry}>Try again</button>
          </Notice>
        )}
        {!error && !requests && <Notice>Loading requests…</Notice>}
        {requests?.length === 0 && (
          <div className="request-empty">
            <h3>No requests yet</h3>
            <p><a href="/requests/new" onClick={onFollow}>Apply for leave</a> to get started.</p>
          </div>
        )}
        {requests?.length > 0 && <RequestTable requests={requests} onFollow={onFollow} />}
      </section>
    </>
  );
}
