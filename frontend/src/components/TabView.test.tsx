import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StrictMode } from "react";
import { createApiClient } from "../api/client";
import { simulatedLookup } from "../test/simulatedLookup";
import { TabView, type TabLayout } from "./TabView";

// alphaTab cannot render in jsdom, so the module is replaced by a small fake that records what the
// component does with it. `factoryCalls` shows how often the real module would have been imported.
const mock = vi.hoisted(() => {
  type Listener = (...args: unknown[]) => void;
  const emitter = () => {
    const listeners: Listener[] = [];
    return {
      on: (listener: Listener) => {
        listeners.push(listener);
      },
      fire: (...args: unknown[]) => {
        for (const listener of listeners) listener(...args);
      },
    };
  };

  const state = {
    factoryCalls: 0,
    instances: [] as FakeApi[],
    lookup: null as unknown,
    failConstruct: false,
  };

  class FakeApi {
    readonly postRenderFinished = emitter();
    readonly error = emitter();
    readonly texes: string[] = [];
    readonly destroy = vi.fn();
    readonly renderer: { boundsLookup: unknown; resizeRender: ReturnType<typeof vi.fn> };

    constructor(
      readonly host: HTMLElement,
      readonly settings: unknown,
    ) {
      if (state.failConstruct) {
        throw new Error("construct failed");
      }
      this.renderer = { boundsLookup: state.lookup, resizeRender: vi.fn() };
      state.instances.push(this);
    }

    tex(tex: string): void {
      this.texes.push(tex);
    }
  }

  return { FakeApi, state };
});

vi.mock("@coderline/alphatab", () => {
  mock.state.factoryCalls += 1;
  return { AlphaTabApi: mock.FakeApi };
});

const SONG_ID = "song-1";
const TEX = "\\title \"x\"\n.\n0.6.8 0.6.8 3.6.8 |\n";

/** song.json with three events, so the expected beat count is 3. */
const SONG_JSON = { format_version: 1, measures: [{ events: [{}, {}] }, { events: [{}] }] };

/** The URL of a fetch input, for matching requests. */
function urlOf(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.href;
  return input.url;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** Serves the two song files. `serve.texStatus` can be changed between calls to simulate a failure. */
function songFetch(serve: { texStatus: number } = { texStatus: 200 }) {
  return vi.fn<typeof fetch>((input) => {
    const url = urlOf(input);
    if (url.includes("song.alphatex")) {
      return Promise.resolve(new Response(serve.texStatus === 200 ? TEX : "nope", { status: serve.texStatus }));
    }
    if (url.includes("song.json")) {
      return Promise.resolve(jsonResponse(SONG_JSON));
    }
    return Promise.resolve(new Response("not found", { status: 404 }));
  });
}

function clientFor(fetchFn: typeof fetch) {
  return createApiClient({ token: "tok", fetchFn });
}

/** Fire the post-render event of the most recent alphaTab instance. */
function finishRender(): void {
  const api = mock.state.instances.at(-1);
  if (api === undefined) throw new Error("alphaTab was not created");
  act(() => {
    api.postRenderFinished.fire();
  });
}

beforeEach(() => {
  mock.state.instances.length = 0;
  mock.state.lookup = simulatedLookup([{ y: 0, h: 100, right: 300, bars: [[0, 480], [960]] }]);
  mock.state.failConstruct = false;
});

describe("TabView", () => {
  it("imports alphaTab lazily, only once, when the first view mounts", async () => {
    expect(mock.state.factoryCalls).toBe(0);
    const fetchFn = songFetch();
    const first = render(
      <TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} />,
    );
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    first.unmount();

    const fetchAgain = songFetch();
    render(<TabView songId={SONG_ID} client={clientFor(fetchAgain)} fetchFn={fetchAgain} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(2);
    });
    expect(mock.state.factoryCalls).toBe(1);
  });

  it("shows a loading state, then reports the beat bounds after the render", async () => {
    const fetchFn = songFetch();
    const onLayout = vi.fn<(layout: TabLayout) => void>();
    render(
      <TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} onLayout={onLayout} />,
    );
    expect(screen.getByRole("status").textContent).toContain("Loading the tab");

    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    finishRender();

    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(onLayout).toHaveBeenCalledTimes(1);
    const layout = onLayout.mock.calls[0]?.[0];
    expect(layout?.beatBounds.map((b) => b.tick)).toEqual([0, 480, 960]);
    expect(layout?.rowsContainer).toBe(screen.getByTestId("tab-host"));
  });

  it("loads the alphatex through the API client and passes the TAB-only settings", async () => {
    const fetchFn = songFetch();
    render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    const urls = fetchFn.mock.calls.map((call) => urlOf(call[0]));
    expect(urls).toContain("/media/song-1/song.alphatex?t=tok");
    expect(urls).toContain("/media/song-1/song.json?t=tok");

    const api = mock.state.instances[0];
    expect(api?.texes).toEqual([TEX]);
    expect(api?.settings).toMatchObject({
      display: { staveProfile: "tab" },
      player: { playerMode: "disabled", enableCursor: false },
    });
  });

  it("shows an error banner when the number of beats differs from the events", async () => {
    mock.state.lookup = simulatedLookup([{ y: 0, h: 100, right: 300, bars: [[0, 480]] }]);
    const fetchFn = songFetch();
    const onLayout = vi.fn<(layout: TabLayout) => void>();
    render(
      <TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} onLayout={onLayout} />,
    );
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    finishRender();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("The tab shows 2 beats, but the song has 3 events.");
    expect(onLayout).not.toHaveBeenCalled();
  });

  it("shows an error banner with retry when a song file cannot be fetched, and retry succeeds", async () => {
    const serve = { texStatus: 500 };
    const fetchFn = songFetch(serve);
    render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} />);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("The tab could not be loaded.");
    expect(mock.state.instances).toHaveLength(0);

    serve.texStatus = 200;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));

    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the error banner when alphaTab reports an error", async () => {
    const fetchFn = songFetch();
    render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    act(() => {
      mock.state.instances[0]?.error.fire(new Error("boom"));
    });
    expect((await screen.findByRole("alert")).textContent).toContain("The tab could not be loaded.");
  });

  it("destroys alphaTab on unmount", async () => {
    const fetchFn = songFetch();
    const { unmount } = render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    const api = mock.state.instances[0];
    unmount();
    expect(api?.destroy).toHaveBeenCalledTimes(1);
  });

  it("does not create alphaTab when it unmounts before the song has loaded", async () => {
    let release: (() => void) | undefined;
    const slowFetch = vi.fn<typeof fetch>(
      (input) =>
        new Promise<Response>((resolve) => {
          release = () => {
            resolve(new Response(urlOf(input).includes("alphatex") ? TEX : JSON.stringify(SONG_JSON)));
          };
        }),
    );
    const { unmount } = render(
      <TabView songId={SONG_ID} client={clientFor(slowFetch)} fetchFn={slowFetch} />,
    );
    unmount();
    await act(async () => {
      release?.();
      await Promise.resolve();
    });
    expect(mock.state.instances).toHaveLength(0);
  });

  it("reports the tick of a click on a beat", async () => {
    mock.state.lookup = {
      ...simulatedLookup([{ y: 0, h: 100, right: 300, bars: [[0, 480], [960]] }]),
      getBeatAtPos: vi.fn(() => ({ absolutePlaybackStart: 480 })),
    };
    const fetchFn = songFetch();
    const onBeatClick = vi.fn<(tick: number) => void>();
    render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} onBeatClick={onBeatClick} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    finishRender();

    fireEvent.click(screen.getByTestId("tab-host"), { clientX: 30, clientY: 20 });
    expect(onBeatClick).toHaveBeenCalledWith(480);
  });
});

describe("TabView lifecycle and events", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("resizes only after the first render has finished, and disconnects on unmount", async () => {
    const created: FakeObserver[] = [];
    class FakeObserver {
      readonly observe = vi.fn();
      readonly disconnect = vi.fn();
      constructor(readonly callback: () => void) {
        created.push(this);
      }
    }
    vi.stubGlobal("ResizeObserver", FakeObserver);
    const fetchFn = songFetch();
    const { unmount } = render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    const api = mock.state.instances[0];
    expect(created).toHaveLength(1);

    created[0]?.callback();
    expect(api?.renderer.resizeRender).not.toHaveBeenCalled();

    finishRender();
    created[0]?.callback();
    expect(api?.renderer.resizeRender).toHaveBeenCalledTimes(1);

    unmount();
    expect(created[0]?.disconnect).toHaveBeenCalledTimes(1);
  });

  it("removes the click listener on unmount, so a later click reports nothing", async () => {
    mock.state.lookup = {
      ...simulatedLookup([{ y: 0, h: 100, right: 300, bars: [[0, 480], [960]] }]),
      getBeatAtPos: vi.fn(() => ({ absolutePlaybackStart: 480 })),
    };
    const fetchFn = songFetch();
    const onBeatClick = vi.fn<(tick: number) => void>();
    const { unmount } = render(
      <TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} onBeatClick={onBeatClick} />,
    );
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    finishRender();

    const host = screen.getByTestId("tab-host");
    const removeSpy = vi.spyOn(host, "removeEventListener");
    unmount();
    expect(removeSpy).toHaveBeenCalledWith("click", expect.any(Function));

    fireEvent.click(host, { clientX: 1, clientY: 1 });
    expect(onBeatClick).not.toHaveBeenCalled();
  });

  it("passes the click position relative to the rows container", async () => {
    const getBeatAtPos = vi.fn(() => ({ absolutePlaybackStart: 480 }));
    mock.state.lookup = {
      ...simulatedLookup([{ y: 0, h: 100, right: 300, bars: [[0, 480], [960]] }]),
      getBeatAtPos,
    };
    const fetchFn = songFetch();
    const onBeatClick = vi.fn<(tick: number) => void>();
    render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} onBeatClick={onBeatClick} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    finishRender();

    const host = screen.getByTestId("tab-host");
    vi.spyOn(host, "getBoundingClientRect").mockReturnValue({
      left: 100,
      top: 50,
      right: 400,
      bottom: 300,
      width: 300,
      height: 250,
      x: 100,
      y: 50,
      toJSON: () => ({}),
    });
    fireEvent.click(host, { clientX: 130, clientY: 70 });
    expect(getBeatAtPos).toHaveBeenCalledWith(30, 20);
    expect(onBeatClick).toHaveBeenCalledWith(480);
  });

  it("clears the mismatch alert after a retry with a matching beat count", async () => {
    mock.state.lookup = simulatedLookup([{ y: 0, h: 100, right: 300, bars: [[0, 480]] }]);
    const fetchFn = songFetch();
    const onLayout = vi.fn<(layout: TabLayout) => void>();
    render(<TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} onLayout={onLayout} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    finishRender();
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(onLayout).not.toHaveBeenCalled();

    mock.state.lookup = simulatedLookup([{ y: 0, h: 100, right: 300, bars: [[0, 480], [960]] }]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(2);
    });
    finishRender();

    expect(screen.queryByRole("alert")).toBeNull();
    expect(onLayout).toHaveBeenCalledTimes(1);
    expect(onLayout.mock.calls[0]?.[0].beatBounds).toHaveLength(3);
  });

  it("drops a load that finishes after the song changed, and loads only the new song", async () => {
    const releases: (() => void)[] = [];
    const fetchFn = vi.fn<typeof fetch>((input) => {
      const url = urlOf(input);
      const body = url.includes("song.alphatex")
        ? url.includes("song-2")
          ? "tex of song-2"
          : "tex of song-1"
        : JSON.stringify(SONG_JSON);
      if (url.includes("/media/song-2/")) {
        return Promise.resolve(new Response(body));
      }
      return new Promise<Response>((resolve) => {
        releases.push(() => {
          resolve(new Response(body));
        });
      });
    });
    const client = clientFor(fetchFn);
    const { rerender } = render(<TabView songId="song-1" client={client} fetchFn={fetchFn} />);
    rerender(<TabView songId="song-2" client={client} fetchFn={fetchFn} />);
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });

    await act(async () => {
      for (const release of releases) release();
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(mock.state.instances).toHaveLength(1);
    expect(mock.state.instances[0]?.texes).toEqual(["tex of song-2"]);
  });

  it("keeps exactly one live alphaTab instance under StrictMode's double mount", async () => {
    const fetchFn = songFetch();
    render(
      <StrictMode>
        <TabView songId={SONG_ID} client={clientFor(fetchFn)} fetchFn={fetchFn} />
      </StrictMode>,
    );
    await waitFor(() => {
      expect(mock.state.instances).toHaveLength(1);
    });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    const live = mock.state.instances.filter((api) => api.destroy.mock.calls.length === 0);
    expect(mock.state.instances).toHaveLength(1);
    expect(live).toHaveLength(1);
  });
});
