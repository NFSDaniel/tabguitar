import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { ConcreteGuitarSource } from "../api/client";
import { en } from "../i18n/en";
import { fakeClient, jsonResponse } from "../test/fakeApi";
import { TabArea } from "./TabArea";

// TabView needs alphaTab; this fake reports a score as soon as it mounts, like a finished layout.
const fakeScore = vi.hoisted(() => ({ value: { title: "", artist: "" } }));

vi.mock("./TabView", () => ({
  TabView: ({ onScoreReady }: { onScoreReady?: (score: unknown) => void }) => {
    queueMicrotask(() => onScoreReady?.(fakeScore.value));
    return <div className="tab-view" />;
  },
}));

const WEAK_TEXT = /No clear guitar found/;

/** A client whose guitar-presence file for `songId` answers with `body` (or 404 when undefined). */
function clientWith(songId: string, body?: unknown) {
  const routes =
    body === undefined
      ? {}
      : { [`GET /media/${songId}/analysis/guitar_presence.json`]: () => jsonResponse(body) };
  return fakeClient(routes);
}

const presence = (weak: boolean, source_used?: ConcreteGuitarSource) => ({
  guitar_rms: 0.02,
  mix_rms: 0.3,
  ratio: 0.07,
  weak,
  ...(source_used === undefined ? {} : { source_used }),
});

describe("TabArea heading", () => {
  it("shows 'Artist - Title' once the score is ready", async () => {
    fakeScore.value = { title: "A Very Long Song Title", artist: "Some Artist" };
    const { client } = clientWith("s1");
    render(<TabArea songId="s1" playback={null} onSeek={vi.fn()} client={client} />);
    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading.textContent).toBe("Some Artist - A Very Long Song Title");
    expect(heading.getAttribute("title")).toBe("Some Artist - A Very Long Song Title");
  });

  it("shows only the title when the artist is empty", async () => {
    fakeScore.value = { title: "Untitled take", artist: "" };
    const { client } = clientWith("s2");
    render(<TabArea songId="s2" playback={null} onSeek={vi.fn()} client={client} />);
    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading.textContent).toBe("Untitled take");
  });

  it("shows no heading without a song", () => {
    render(<TabArea songId={null} playback={null} onSeek={vi.fn()} />);
    expect(screen.queryByRole("heading")).toBeNull();
  });
});

describe("TabArea weak-guitar notice", () => {
  it("warns when the guitar-presence check says the guitar is weak", async () => {
    const { client, fetchFn } = clientWith("s3", presence(true));
    render(<TabArea songId="s3" playback={null} onSeek={vi.fn()} client={client} />);
    expect(await screen.findByText(en["tab.weakGuitar"])).toBeTruthy();
    expect(fetchFn).toHaveBeenCalledTimes(1);
  });

  it("shows the guitar+other weak notice when source_used is guitar+other", async () => {
    const { client } = clientWith("s3b", presence(true, "guitar+other"));
    render(<TabArea songId="s3b" playback={null} onSeek={vi.fn()} client={client} />);
    expect(await screen.findByText(en["tab.weakGuitar.guitarOther"])).toBeTruthy();
  });

  it("shows the melodic weak notice when source_used is melodic", async () => {
    const { client } = clientWith("s3c", presence(true, "melodic"));
    render(<TabArea songId="s3c" playback={null} onSeek={vi.fn()} client={client} />);
    expect(await screen.findByText(en["tab.weakGuitar.melodic"])).toBeTruthy();
  });

  it("shows the full-mix notice when source_used is mix", async () => {
    const { client } = clientWith("s3d", presence(true, "mix"));
    render(<TabArea songId="s3d" playback={null} onSeek={vi.fn()} client={client} />);
    expect(await screen.findByText(en["tab.weakGuitar.mix"])).toBeTruthy();
  });

  it("shows nothing when the guitar is clear", async () => {
    const { client, fetchFn } = clientWith("s4", presence(false));
    render(<TabArea songId="s4" playback={null} onSeek={vi.fn()} client={client} />);
    await waitFor(() => {
      expect(fetchFn).toHaveBeenCalledTimes(1);
    });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByText(WEAK_TEXT)).toBeNull();
  });

  it("shows nothing when the check is missing (older songs)", async () => {
    const { client, fetchFn } = clientWith("s5");
    render(<TabArea songId="s5" playback={null} onSeek={vi.fn()} client={client} />);
    await waitFor(() => {
      expect(fetchFn).toHaveBeenCalledTimes(1);
    });
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByText(WEAK_TEXT)).toBeNull();
  });

  it("drops the notice when another song without a weak guitar opens", async () => {
    const { client } = fakeClient({
      "GET /media/w/analysis/guitar_presence.json": () => jsonResponse(presence(true)),
      "GET /media/c/analysis/guitar_presence.json": () => jsonResponse(presence(false)),
    });
    const view = render(<TabArea songId="w" playback={null} onSeek={vi.fn()} client={client} />);
    expect(await screen.findByText(WEAK_TEXT)).toBeTruthy();
    view.rerender(<TabArea songId="c" playback={null} onSeek={vi.fn()} client={client} />);
    expect(screen.queryByText(WEAK_TEXT)).toBeNull();
  });
});
