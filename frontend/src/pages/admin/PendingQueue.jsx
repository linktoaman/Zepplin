import Notice from '../../components/Notice.jsx';
import RequestTable from '../../components/requests/RequestTable.jsx';

export default function PendingQueue({ resource, onFollow, retry }) {
  const { requests, error } = resource ?? {};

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
          <p className="portal-eyebrow">Administrator review</p>
          <h1>Pending queue</h1>
          <p>Check eligibility and leave balances in your existing records before deciding.</p>
        </div>
      </header>
      <section className="portal-card portal-section request-history" aria-labelledby="pending-title">
        <div className="portal-section-heading">
          <h2 id="pending-title">Requests awaiting review</h2>
          {requests && (
            <span className="portal-badge admin-queue-count" role="status">
              {requests.length} {requests.length === 1 ? 'request' : 'requests'}
            </span>
          )}
        </div>
        {error && (
          <Notice tone="error">
            Could not load the pending queue. <button type="button" onClick={retry}>Retry</button>
          </Notice>
        )}
        {!error && !requests && <Notice>Loading pending requests…</Notice>}
        {requests?.length === 0 && (
          <div className="request-empty">
            <h3>No pending requests</h3>
            <p>New leave requests will appear here when they are ready for review.</p>
          </div>
        )}
        {requests?.length > 0 && (
          <RequestTable requests={requests} onFollow={onFollow} adminReview />
        )}
      </section>
    </>
  );
}
