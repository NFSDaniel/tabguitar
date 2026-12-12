import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { en } from "../i18n/en";
import { BottomNav } from "./BottomNav";

describe("BottomNav", () => {
  it("marks My songs as the current item at first", () => {
    render(<BottomNav />);

    const songs = screen.getByRole("button", { name: en["nav.songs"] });
    expect(songs.getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("button", { name: en["nav.import"] }).getAttribute("aria-current")).toBeNull();
  });

  it("moves the current marker when another item is pressed", () => {
    render(<BottomNav />);

    fireEvent.click(screen.getByRole("button", { name: en["nav.settings"] }));

    expect(screen.getByRole("button", { name: en["nav.settings"] }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(screen.getByRole("button", { name: en["nav.songs"] }).getAttribute("aria-current")).toBeNull();
  });
});
