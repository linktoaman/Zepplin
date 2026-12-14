const statuses = {
  Pending: { tone: 'amber', icon: <><circle cx="8" cy="8" r="6" /><path d="M8 4.5V8l2 1.5" /></> },
  Approved: { tone: 'green', icon: <path d="m3.5 8 3 3 6-6" /> },
  Declined: { tone: 'rose', icon: <path d="m4.5 4.5 7 7m0-7-7 7" /> },
  Withdrawn: { tone: 'blue', icon: <path d="M4 8h8" /> },
};

export default function StatusTag({ status }) {
  const { tone, icon } = statuses[status];
  return (
    <span className={`request-status request-status--${tone}`}>
      <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {icon}
      </svg>
      {status}
    </span>
  );
}
