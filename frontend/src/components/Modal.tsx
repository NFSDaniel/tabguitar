import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef } from "react";

/** Elements a user can reach with the Tab key inside a dialog. */
const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export interface ModalProps {
  title: string;
  onClose: () => void;
  /** False while an operation runs that must not be interrupted: Escape is then ignored. */
  escapeCloses?: boolean;
  children: ReactNode;
}

/** Keep Tab and Shift+Tab inside the dialog, wrapping at both ends. */
function trapFocus(event: KeyboardEvent<HTMLElement>, dialog: HTMLElement): void {
  const items = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE));
  const first = items.at(0);
  const last = items.at(-1);
  if (first === undefined || last === undefined) {
    return;
  }
  const active = document.activeElement;
  const outside = active === null || !dialog.contains(active);
  if (event.shiftKey && (active === first || outside)) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || outside)) {
    event.preventDefault();
    first.focus();
  }
}

/**
 * A modal dialog over the window. Focus moves to the first control on open and returns to the element
 * that had focus when the dialog closes. Escape closes it unless `escapeCloses` is false.
 */
export function Modal({ title, onClose, escapeCloses = true, children }: ModalProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialogRef.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    return () => {
      previous?.focus();
    };
  }, []);

  // Escape is listened for on the document: focus can be lost when a focused button leaves the dialog.
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });
  useEffect(() => {
    if (!escapeCloses) {
      return;
    }
    const onDocumentKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onCloseRef.current();
      }
    };
    document.addEventListener("keydown", onDocumentKeyDown);
    return () => {
      document.removeEventListener("keydown", onDocumentKeyDown);
    };
  }, [escapeCloses]);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Tab" && dialogRef.current !== null) {
      trapFocus(event, dialogRef.current);
    }
  };

  return (
    <div className="modal-backdrop">
      <div
        ref={dialogRef}
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={onKeyDown}
      >
        <h2 id={titleId} className="modal-title">
          {title}
        </h2>
        {children}
      </div>
    </div>
  );
}
