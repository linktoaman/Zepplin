export default function Notice({ children, tone = 'info', ref }) {
  return (
    <div
      className={`portal-notice portal-notice--${tone}`}
      role={tone === 'error' ? 'alert' : 'status'}
      ref={ref}
      tabIndex={-1}
    >
      {children}
    </div>
  );
}
