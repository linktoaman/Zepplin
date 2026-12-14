import { useLayoutEffect, useRef } from 'react';

export default function ConfirmDialog({ title, children, action, pending, onCancel }) {
  const dialogRef = useRef(null);
  const cancelRef = useRef(null);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    dialog.showModal();
    cancelRef.current.focus();
    return () => dialog.close();
  }, []);

  function cancel() {
    if (!pending) {
      dialogRef.current.close();
      onCancel();
    }
  }

  return (
    <dialog
      className="portal-dialog"
      ref={dialogRef}
      aria-labelledby="confirm-title"
      aria-describedby="confirm-description"
      onCancel={(event) => { event.preventDefault(); cancel(); }}
    >
      <h2 id="confirm-title">{title}</h2>
      <p id="confirm-description">{children}</p>
      <form action={action} aria-busy={pending} className="portal-actions">
        <button type="button" ref={cancelRef} onClick={cancel} disabled={pending}>Cancel</button>
        <button type="submit" className="portal-primary" disabled={pending}>
          {pending ? 'Working…' : 'Confirm'}
        </button>
      </form>
    </dialog>
  );
}
