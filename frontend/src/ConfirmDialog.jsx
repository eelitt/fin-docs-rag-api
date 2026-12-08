import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import "./ConfirmDialog.css";

export function ConfirmDialog({ name, onConfirm, onCancel }) {
  const dialogRef = useRef(null);
  const onCancelRef = useRef(onCancel);
  const onConfirmRef = useRef(onConfirm);
  onCancelRef.current = onCancel;
  onConfirmRef.current = onConfirm;

  useEffect(() => {
    const root = dialogRef.current;
    const previous = document.activeElement;
    const focusable = () =>
      [...root.querySelectorAll("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")];
    focusable()[0]?.focus();

    function onKey(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onCancelRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const items = focusable();
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, []);

  return createPortal(
    <div className="confirm-backdrop">
      <div
        className="confirm-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        ref={dialogRef}
      >
        <h2 id="confirm-title">Delete {name}?</h2>
        <p>This removes the PDF and any report.</p>
        <div className="confirm-actions">
          <button type="button" className="confirm-cancel" onClick={() => onCancelRef.current()}>
            Cancel
          </button>
          <button type="button" className="confirm-delete" onClick={() => onConfirmRef.current()}>
            Delete
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
