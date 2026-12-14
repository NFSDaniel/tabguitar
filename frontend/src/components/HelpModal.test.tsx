import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { en } from "../i18n/en";
import { fakeClient, jsonResponse } from "../test/fakeApi";
import { HelpModal } from "./HelpModal";

const DIAGNOSTICS = { version: "1.2.3", os: "Windows 11", log_tail: ["log line"] };

function setClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
}

function renderHelp() {
  const { client } = fakeClient({ "GET /api/diagnostics": () => jsonResponse(DIAGNOSTICS) });
  const onClose = vi.fn();
  render(<HelpModal client={client} onClose={onClose} />);
  return { onClose };
}

afterEach(() => {
  Reflect.deleteProperty(navigator, "clipboard");
});

describe("HelpModal", () => {
  it("shows the usage tips", () => {
    renderHelp();

    screen.getByText(en["help.tip.import"]);
    screen.getByText(en["help.tip.playback"]);
    // Tips list has 6 items (the ul.help-tips)
    const tipsList = screen.getByTestId("help-tips-list");
    expect(tipsList).toBeDefined();
    const tipItems = tipsList.querySelectorAll("li");
    expect(tipItems.length).toBe(6);
  });

  it("copies the diagnostics text and reports it", async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve());
    setClipboard(writeText);
    renderHelp();

    fireEvent.click(screen.getByRole("button", { name: en["help.copyDiagnostics"] }));

    expect(await screen.findByText(en["help.copied"])).toBeDefined();
    expect(writeText).toHaveBeenCalledWith("TabStudio 1.2.3\nWindows 11\nlog line");
  });

  it("reports when the clipboard refuses the text", async () => {
    setClipboard(() => Promise.reject(new Error("denied")));
    renderHelp();

    fireEvent.click(screen.getByRole("button", { name: en["help.copyDiagnostics"] }));

    expect(await screen.findByText(en["help.copyFailed"])).toBeDefined();
  });

  it("closes with the Close button", () => {
    const { onClose } = renderHelp();

    fireEvent.click(screen.getByRole("button", { name: en["common.close"] }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
