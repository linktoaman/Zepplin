const employeeLinks = [
  ['/requests', 'My requests'],
  ['/requests/new', 'Apply for leave'],
];

const adminLinks = [
  ['/admin/requests', 'Pending queue'],
  ['/admin/accounts', 'Employee accounts'],
];

export default function PortalShell({
  account, path, theme, onTheme, onNavigate, onSignOut, children,
}) {
  const isAdmin = account?.role === 'admin';
  const roleLabel = isAdmin ? 'Administrator' : 'Employee';
  const initials = account?.display_name.trim().split(/\s+/).slice(0, 2)
    .map((part) => Array.from(part)[0]).join('').toUpperCase();

  function follow(event, destination) {
    if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey
      && !event.altKey) {
      event.preventDefault();
      onNavigate(destination);
    }
  }

  return (
    <div className={`portal ${account ? 'portal--signed-in' : 'portal--guest'}`} data-theme={theme}>
      <a className="portal-skip" href="#portal-main">Skip to main content</a>
      <header className="portal-rail">
        <div className="portal-brand">
          <span className="portal-brand-icon" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65">
              <rect x="3" y="5" width="18" height="16" rx="3" />
              <path d="M7 3v5m10-5v5M3 11h18m-12 5 2 2 4-4" />
            </svg>
          </span>
          <div><strong>Zepplin</strong><span>Leave portal</span></div>
        </div>
        {account && (
          <nav aria-label={`${roleLabel} navigation`} className="portal-nav">
            {(isAdmin ? adminLinks : employeeLinks).map(([destination, label]) => (
              <a
                key={destination}
                href={destination}
                aria-current={path === destination ? 'page' : undefined}
                onClick={(event) => follow(event, destination)}
              >
                {label}
              </a>
            ))}
          </nav>
        )}
        <div className="portal-rail-controls">
          {account && (
            <div className="portal-identity">
              <span className="portal-avatar" aria-hidden="true">{initials}</span>
              <div><strong>{account.display_name}</strong><span>{roleLabel}</span></div>
            </div>
          )}
          <div className="portal-actions">
            <button type="button" onClick={onTheme}>
              {theme === 'dark' ? 'Light theme' : 'Dark theme'}
            </button>
            {account && <button type="button" onClick={onSignOut}>Sign out</button>}
          </div>
        </div>
      </header>
      <main id="portal-main" className="portal-main" tabIndex={-1}>{children}</main>
    </div>
  );
}
