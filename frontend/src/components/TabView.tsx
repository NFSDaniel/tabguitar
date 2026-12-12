import { useEffect, useRef, useState } from "react";
import type { model } from "@coderline/alphatab";
import { getApiClient, type ApiClient } from "../api/client";
import { buildBeatBounds, type BeatBound } from "../tab/beatBounds";
import { buildTabSettings } from "../tab/alphaTabSettings";
import { loadAlphaTab } from "../tab/alphaTabLoader";
import { checkBeatInvariant } from "../tab/invariant";
import { readTabPalette } from "../tab/palette";
import { loadTabSource } from "../tab/tabSource";
import { t } from "../i18n/t";

/** What the TAB view reports after each successful layout (plan §4.7). */
export interface TabLayout {
  /** One entry per beat, sorted by tick. */
  readonly beatBounds: readonly BeatBound[];
  /** The element alphaTab lays the rows into (its coordinate origin). */
  readonly rowsContainer: HTMLElement;
}

export interface TabViewProps {
  songId: string;
  /** Called after every successful layout, including after resize. Not called when the beat invariant fails. */
  onLayout?: (layout: TabLayout) => void;
  /** Called with the tick of the beat under a click on the TAB (for seek in Step 29). */
  onBeatClick?: (tick: number) => void;
  /** Called with the score once the TAB is laid out and passed the beat check (used by export). */
  onScoreReady?: (score: model.Score) => void;
  /** API client; defaults to the app-wide client. */
  client?: ApiClient;
  /** Fetch used for the song files; defaults to the global fetch. */
  fetchFn?: typeof fetch;
}

/** Module-level so the default is stable: an inline arrow would re-run the load effect on every render. */
const defaultFetch: typeof fetch = (input, init) => fetch(input, init);

type Status =
  | { readonly kind: "loading" }
  | { readonly kind: "ready" }
  | { readonly kind: "error"; readonly message: string };

/** The TAB of one song, rendered by alphaTab (tab staff only, player and cursor off). */
export function TabView({ songId, onLayout, onBeatClick, onScoreReady, client, fetchFn }: TabViewProps) {
  const [status, setStatus] = useState<Status>({ kind: "loading" });
  const [attempt, setAttempt] = useState(0);
  const hostRef = useRef<HTMLDivElement>(null);

  // Callbacks are read through refs, so a new callback identity does not reload the score.
  const onLayoutRef = useRef(onLayout);
  const onBeatClickRef = useRef(onBeatClick);
  const onScoreReadyRef = useRef(onScoreReady);
  useEffect(() => {
    onLayoutRef.current = onLayout;
    onBeatClickRef.current = onBeatClick;
    onScoreReadyRef.current = onScoreReady;
  });

  const resolvedClient = client ?? getApiClient();
  const resolvedFetch = fetchFn ?? defaultFetch;

  useEffect(() => {
    const host = hostRef.current;
    if (host === null) {
      return;
    }
    // An object, so the flag is not narrowed to `false` by control-flow analysis across awaits.
    const life = { disposed: false };
    let rendered: { destroy(): void } | null = null;
    let detachClick: (() => void) | null = null;

    // alphaTab only re-renders on window resizes by itself. A pane that gets its width later (or
    // resizes inside the window) is handled here, once a score exists.
    let hasScore = false;
    let observer: ResizeObserver | null = null;

    const fail = (message: string) => {
      if (!life.disposed) {
        setStatus({ kind: "error", message });
      }
    };

    void (async () => {
      try {
        const [source, alphaTab] = await Promise.all([
          loadTabSource(resolvedClient, songId, resolvedFetch),
          loadAlphaTab(),
        ]);
        if (life.disposed) {
          return;
        }
        const palette = readTabPalette(getComputedStyle(document.documentElement));
        const api = new alphaTab.AlphaTabApi(host, buildTabSettings(palette));
        rendered = api;
        api.error.on(() => {
          fail(t("tab.loadFailed"));
        });
        api.postRenderFinished.on(() => {
          if (life.disposed) {
            return;
          }
          hasScore = true;
          const bounds = buildBeatBounds(api.renderer.boundsLookup);
          const check = checkBeatInvariant(source.expectedBeats, bounds.length);
          if (!check.ok) {
            fail(t("tab.beatMismatch", { expected: check.expected, actual: check.actual }));
            return;
          }
          const surface = host.querySelector<HTMLElement>(".at-surface") ?? host;
          setStatus({ kind: "ready" });
          onLayoutRef.current?.({ beatBounds: bounds, rowsContainer: surface });
          const score = api.score;
          if (score) {
            onScoreReadyRef.current?.(score);
          }
        });

        const onClick = (event: globalThis.MouseEvent) => {
          const lookup = api.renderer.boundsLookup;
          if (lookup === null) {
            return;
          }
          const surface = host.querySelector<HTMLElement>(".at-surface") ?? host;
          const rect = surface.getBoundingClientRect();
          const beat = lookup.getBeatAtPos(event.clientX - rect.left, event.clientY - rect.top);
          if (beat !== null) {
            onBeatClickRef.current?.(beat.absolutePlaybackStart);
          }
        };
        host.addEventListener("click", onClick);
        if (typeof ResizeObserver !== "undefined") {
          observer = new ResizeObserver(() => {
            if (hasScore && !life.disposed) {
              api.renderer.resizeRender();
            }
          });
          observer.observe(host);
        }
        detachClick = () => {
          host.removeEventListener("click", onClick);
        };

        api.tex(source.tex);
      } catch {
        fail(t("tab.loadFailed"));
      }
    })();

    return () => {
      life.disposed = true;
      observer?.disconnect();
      detachClick?.();
      rendered?.destroy();
    };
  }, [songId, attempt, resolvedClient, resolvedFetch]);

  const retry = () => {
    setStatus({ kind: "loading" });
    setAttempt((value) => value + 1);
  };

  return (
    <section className="tab-view" aria-label={t("tab.label")}>
      {status.kind === "loading" && (
        <p className="tab-view__status" role="status">
          {t("tab.loading")}
        </p>
      )}
      {status.kind === "error" && (
        <div className="tab-view__banner" role="alert">
          <p>{status.message}</p>
          <button type="button" onClick={retry}>
            {t("tab.retry")}
          </button>
        </div>
      )}
      <div ref={hostRef} className="tab-view__host" data-testid="tab-host" />
    </section>
  );
}
