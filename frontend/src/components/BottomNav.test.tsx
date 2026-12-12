import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { en } from "../i18n/en";
import { BottomNav } from "./BottomNav";

describe("BottomNav", () => {
  it("marks the item whose modal is open as the current one", () => {
    render(<BottomNav current="settings" onSelect={vi.fn()} />);

    expect(screen.getByRole("button", { name: en["nav.settings"] }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("button", { name: en["nav.songs"] }).getAttribute("aria-current")).toBeNull();
  });

  it("marks no item when no modal is open", () => {
    render(<BottomNav current={null} onSelect={vi.fn()} />);

    for (const label of [en["nav.songs"], en["nav.import"], en["nav.settings"], en["nav.help"]]) {
      expect(screen.getByRole("button", { name: label }).getAttribute("aria-current")).toBeNull();
    }
  });

  it("reports the pressed item", () => {
    const onSelect = vi.fn();
    render(<BottomNav current={null} onSelect={onSelect} />);

    fireEvent.click(screen.getByRole("button", { name: en["nav.import"] }));
    fireEvent.click(screen.getByRole("button", { name: en["nav.songs"] }));

    expect(onSelect.mock.calls).toEqual([["import"], ["library"]]);
  });
});
