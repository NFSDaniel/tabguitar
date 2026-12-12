import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { en } from "../i18n/en";
import { t } from "../i18n/t";
import { fakeClient, jsonResponse, urlOf } from "../test/fakeApi";
import { LibraryModal } from "./LibraryModal";

const SONGS = [
  {
    id: "a",
    title: "Creep",
    artist: "Radiohead",
    duration_sec: 238,
    created_at: "2026-03-05T10:00:00",
    tuning: "standard",
    last_position_sec: 0,
    last_speed: 1,
  },
  {
    id: "b",
    title: "Blackbird",
    artist: "The Beatles",
    duration_sec: 138,
    created_at: "2026-01-02T08:00:00",
    tuning: "standard",
    last_position_sec: 0,
    last_speed: 1,
  },
];

function renderLibrary(options: { songs?: unknown; list?: number; remove?: () => Response } = {}) {
  const { client, fetchFn } = fakeClient({
    "GET /api/songs": () => jsonResponse(options.songs ?? SONGS, options.list ?? 200),
    "DELETE /api/songs/a": options.remove ?? (() => new Response(null, { status: 204 })),
  });
  const onOpen = vi.fn();
  const onDeleted = vi.fn();
  const onClose = vi.fn();
  render(<LibraryModal client={client} onOpen={onOpen} onDeleted={onDeleted} onClose={onClose} />);
  return { fetchFn, onOpen, onDeleted, onClose };
}

describe("LibraryModal", () => {
  it("lists the songs numbered, with artist, duration and date", async () => {
    renderLibrary();

    const items = await screen.findAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(within(items[0] as HTMLElement).getByText("Creep")).toBeDefined();
    expect(within(items[0] as HTMLElement).getByText("3:58")).toBeDefined();
    expect(within(items[0] as HTMLElement).getByText("2026-03-05")).toBeDefined();
    expect(screen.getByRole("list").tagName).toBe("OL");
  });

  it("filters by title or artist as the user types", async () => {
    renderLibrary();
    await screen.findByText("Creep");

    fireEvent.change(screen.getByRole("searchbox", { name: en["library.filterLabel"] }), {
      target: { value: "beatles" },
    });

    expect(screen.queryByText("Creep")).toBeNull();
    screen.getByText("Blackbird");
  });

  it("shows the empty state when there are no songs and the no-match state for a filter", async () => {
    renderLibrary({ songs: [] });
    await screen.findByText(en["library.empty"]);
  });

  it("shows no match text when the filter hides every song", async () => {
    renderLibrary();
    await screen.findByText("Creep");

    fireEvent.change(screen.getByRole("searchbox", { name: en["library.filterLabel"] }), {
      target: { value: "zzz" },
    });
    screen.getByText(en["library.noMatches"]);
  });

  it("shows the error state when the list cannot be loaded", async () => {
    renderLibrary({ list: 500, songs: { error: "x" } });
    await screen.findByRole("alert");
    expect(screen.getByRole("alert").textContent).toBe(en["library.loadFailed"]);
  });

  it("opens a song with its Open button", async () => {
    const { onOpen } = renderLibrary();
    await screen.findByText("Creep");

    fireEvent.click(screen.getByRole("button", { name: t("library.openAria", { title: "Creep" }) }));
    expect(onOpen).toHaveBeenCalledWith("a");
  });

  it("asks for confirmation before deleting and does nothing on Cancel", async () => {
    const { fetchFn } = renderLibrary();
    await screen.findByText("Creep");

    fireEvent.click(screen.getByRole("button", { name: t("library.deleteAria", { title: "Creep" }) }));
    screen.getByRole("group", { name: t("library.confirmLabel", { title: "Creep" }) });
    fireEvent.click(screen.getByRole("button", { name: en["common.cancel"] }));

    expect(screen.queryByRole("group")).toBeNull();
    expect(fetchFn.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false);
  });

  it("deletes the song after confirmation and removes it from the list", async () => {
    const { fetchFn, onDeleted } = renderLibrary();
    await screen.findByText("Creep");

    fireEvent.click(screen.getByRole("button", { name: t("library.deleteAria", { title: "Creep" }) }));
    fireEvent.click(screen.getByRole("button", { name: en["library.confirmYes"] }));

    await waitFor(() => {
      expect(onDeleted).toHaveBeenCalledWith("a");
    });
    expect(screen.queryByText("Creep")).toBeNull();
    expect(fetchFn.mock.calls.some(([input, init]) => init?.method === "DELETE" && urlOf(input) === "/api/songs/a")).toBe(
      true,
    );
  });

  it("shows the busy message when the song is in use", async () => {
    const { onDeleted } = renderLibrary({ remove: () => jsonResponse({ error: "busy", message: "x" }, 409) });
    await screen.findByText("Creep");

    fireEvent.click(screen.getByRole("button", { name: t("library.deleteAria", { title: "Creep" }) }));
    fireEvent.click(screen.getByRole("button", { name: en["library.confirmYes"] }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(en["library.error.busy"]);
    expect(onDeleted).not.toHaveBeenCalled();
    screen.getByText("Creep");
  });

  it("shows the generic delete message for other failures", async () => {
    renderLibrary({ remove: () => jsonResponse({ error: "internal", message: "x" }, 500) });
    await screen.findByText("Creep");

    fireEvent.click(screen.getByRole("button", { name: t("library.deleteAria", { title: "Creep" }) }));
    fireEvent.click(screen.getByRole("button", { name: en["library.confirmYes"] }));

    expect((await screen.findByRole("alert")).textContent).toBe(en["library.error.delete"]);
  });
});
