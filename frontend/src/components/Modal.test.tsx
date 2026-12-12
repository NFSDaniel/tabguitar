import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Modal } from "./Modal";

function renderModal(onClose = vi.fn(), escapeCloses = true) {
  render(
    <>
      <button type="button">Outside</button>
      <Modal title="Sample dialog" onClose={onClose} escapeCloses={escapeCloses}>
        <button type="button">First</button>
        <button type="button">Second</button>
      </Modal>
    </>,
  );
  return onClose;
}

describe("Modal", () => {
  it("is a modal dialog named by its title", () => {
    renderModal();

    const dialog = screen.getByRole("dialog", { name: "Sample dialog" });
    expect(dialog.getAttribute("aria-modal")).toBe("true");
  });

  it("moves focus to the first control on open", () => {
    renderModal();

    expect(document.activeElement).toBe(screen.getByRole("button", { name: "First" }));
  });

  it("closes on Escape", () => {
    const onClose = renderModal();

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("ignores Escape when it must not close", () => {
    const onClose = renderModal(vi.fn(), false);

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("keeps Tab inside the dialog, wrapping at both ends", () => {
    renderModal();
    const first = screen.getByRole("button", { name: "First" });
    const second = screen.getByRole("button", { name: "Second" });
    const dialog = screen.getByRole("dialog");

    second.focus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(document.activeElement).toBe(first);

    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(second);
  });

  it("returns focus to the element that opened it when it closes", () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <button
            type="button"
            onClick={() => {
              setOpen(true);
            }}
          >
            Opener
          </button>
          {open && (
            <Modal
              title="Sample"
              onClose={() => {
                setOpen(false);
              }}
            >
              <button type="button">Inside</button>
            </Modal>
          )}
        </>
      );
    }
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "Opener" });

    opener.focus();
    fireEvent.click(opener);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Inside" }));

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(document.activeElement).toBe(opener);
  });
});
