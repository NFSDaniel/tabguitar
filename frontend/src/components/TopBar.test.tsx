import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { en } from "../i18n/en";
import { TopBar, type TopBarProps } from "./TopBar";

function renderTopBar(overrides: Partial<TopBarProps> = {}) {
  const props: TopBarProps = {
    playing: false,
    position: 65,
    duration: 180,
    speed: 1,
    ready: true,
    onTogglePlay: vi.fn(),
    onSeek: vi.fn(),
    onSpeedChange: vi.fn(),
    canExport: true,
    exporting: false,
    onExport: vi.fn(),
    ...overrides,
  };
  render(<TopBar {...props} />);
  return props;
}

describe("TopBar", () => {
  it("shows Play when paused and Pause when playing, and calls onTogglePlay", () => {
    const props = renderTopBar();
    fireEvent.click(screen.getByRole("button", { name: en["transport.play"] }));
    expect(props.onTogglePlay).toHaveBeenCalledTimes(1);
  });

  it("shows Pause while playing", () => {
    renderTopBar({ playing: true });
    screen.getByRole("button", { name: en["transport.pause"] });
  });

  it("shows the position and the total time", () => {
    renderTopBar();
    screen.getByText("1:05 / 3:00");
  });

  it("disables the export button until a score is laid out", () => {
    renderTopBar({ canExport: false });
    const button = screen.getByRole("button", { name: en["export.button"] });
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  it("calls onExport when the export button is pressed", () => {
    const props = renderTopBar();
    fireEvent.click(screen.getByRole("button", { name: en["export.button"] }));
    expect(props.onExport).toHaveBeenCalledTimes(1);
  });

  it("reports seek changes as seconds", () => {
    const props = renderTopBar();
    fireEvent.change(screen.getByRole("slider", { name: en["transport.seek"] }), {
      target: { value: "30" },
    });
    expect(props.onSeek).toHaveBeenCalledWith(30);
  });

  it("offers the three speeds and marks the current one", () => {
    const props = renderTopBar({ speed: 0.75 });
    const pressed = screen.getByRole("button", { name: "Speed 0.75x" });
    expect(pressed.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "Speed 1x" }).getAttribute("aria-pressed")).toBe(
      "false",
    );

    fireEvent.click(screen.getByRole("button", { name: "Speed 0.5x" }));
    expect(props.onSpeedChange).toHaveBeenCalledWith(0.5);
  });

  it("disables play and seek until a song is loaded, but keeps the speed buttons", () => {
    renderTopBar({ ready: false });
    expect(screen.getByRole<HTMLButtonElement>("button", { name: en["transport.play"] }).disabled).toBe(true);
    expect(screen.getByRole<HTMLInputElement>("slider", { name: en["transport.seek"] }).disabled).toBe(true);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Speed 1x" }).disabled).toBe(false);
  });

  it("renders the loop button disabled", () => {
    renderTopBar();
    const loop = screen.getByRole("button", { name: en["transport.loopUnavailable"] });
    expect((loop as HTMLButtonElement).disabled).toBe(true);
  });
});
