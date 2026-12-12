import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { en } from "./i18n/en";
import { t } from "./i18n/t";

describe("App", () => {
  it("renders the transport bar, the tab area, the mixer and the navigation", () => {
    render(<App />);

    // getBy* throws when a region is missing, so each call is an assertion.
    screen.getByRole("button", { name: en["transport.play"] });
    screen.getByRole("region", { name: en["tab.label"] });
    screen.getByRole("complementary", { name: en["mixer.title"] });
    screen.getByRole("navigation", { name: en["nav.label"] });
  });

  it("lists the navigation items in order", () => {
    render(<App />);

    const nav = screen.getByRole("navigation", { name: en["nav.label"] });
    const labels = within(nav)
      .getAllByRole("button")
      .map((button) => button.textContent);
    expect(labels).toEqual([en["nav.songs"], en["nav.import"], en["nav.settings"], en["nav.help"]]);
  });

  it("keeps Play disabled until a song is open", () => {
    render(<App />);

    const play = screen.getByRole("button", { name: en["transport.play"] });
    expect((play as HTMLButtonElement).disabled).toBe(true);
  });

  it("moves the pressed state to the clicked speed", () => {
    render(<App />);

    const half = screen.getByRole("button", { name: t("transport.speedAria", { value: 0.5 }) });
    const normal = screen.getByRole("button", { name: t("transport.speedAria", { value: 1 }) });
    expect(normal.getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(half);
    expect(half.getAttribute("aria-pressed")).toBe("true");
    expect(normal.getAttribute("aria-pressed")).toBe("false");
  });

  it("shows the tab placeholder text", () => {
    render(<App />);

    screen.getByText(en["tab.placeholder"]);
  });
});
