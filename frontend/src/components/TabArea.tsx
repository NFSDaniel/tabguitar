import type { model } from "@coderline/alphatab";
import { useEffect, useRef, useState } from "react";
import { type ApiClient, type ConcreteGuitarSource, getApiClient } from "../api/client";
import { type MessageKey, t } from "../i18n/t";
import type { Playback } from "../player/usePlayer";
import { startCursorLoop } from "../sync/cursorLoop";
import { tickToTime } from "../sync/sync";
import { type TabLayout, TabView } from "./TabView";

export interface TabAreaProps {
  /** The open song, or null for the placeholder. */
  songId: string | null;
  /** Song clock and beat map; null until the audio is ready. */
  playback: Playback | null;
  /** Seek to a position in seconds (a click on a beat of the TAB). */
  onSeek: (seconds: number) => void;
  /** The score of the open song, once it is laid out. */
  onScoreReady?: (songId: string, score: model.Score) => void;
  /** Injectable API client (tests); defaults to the app-wide one. */
  client?: ApiClient;
}

const WEAK_NOTICE_KEY: Record<ConcreteGuitarSource, MessageKey> = {
  guitar: "tab.weakGuitar",
  "guitar+other": "tab.weakGuitar.guitarOther",
  melodic: "tab.weakGuitar.melodic",
  mix: "tab.weakGuitar.mix",
};

/** A layout tagged with the song it belongs to, so a layout of an earlier song is never used. */
type SongLayout = TabLayout & { readonly songId: string };

/** Centre of the window: the TAB of the open song, with the playback cursor. */
export function TabArea({ songId, playback, onSeek, onScoreReady, client }: TabAreaProps) {
  const [layout, setLayout] = useState<SongLayout | null>(null);
  const [heading, setHeading] = useState<{ songId: string; text: string } | null>(null);
  const [weakNotice, setWeakNotice] = useState<{ songId: string; key: MessageKey } | null>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const cursorRef = useRef<HTMLDivElement>(null);

  // The guitar-presence check is advisory: a missing or unreadable file shows no warning.
  const resolvedClient = songId === null ? null : (client ?? getApiClient());
  useEffect(() => {
    if (songId === null || resolvedClient === null) {
      return;
    }
    const life = { disposed: false };
    void resolvedClient.getGuitarPresence(songId).then((presence) => {
      if (!life.disposed) {
        setWeakNotice(
          presence?.weak === true ? { songId, key: WEAK_NOTICE_KEY[presence.source_used] } : null,
        );
      }
    });
    return () => {
      life.disposed = true;
    };
  }, [songId, resolvedClient]);

  useEffect(() => {
    const stage = stageRef.current;
    const cursor = cursorRef.current;
    if (stage === null || cursor === null || playback === null || layout === null || layout.songId !== songId) {
      return;
    }
    const scroller = stage.querySelector<HTMLElement>(".tab-view__host");
    if (scroller === null) {
      return;
    }
    return startCursorLoop({
      clock: playback.clock,
      beatMap: playback.beatMap,
      bounds: layout.beatBounds,
      rowsContainer: layout.rowsContainer,
      cursor,
      scroller,
    });
  }, [playback, layout, songId]);

  if (songId === null) {
    return (
      <section className="tab-area" aria-label={t("tab.label")}>
        <p className="tab-placeholder">{t("tab.placeholder")}</p>
      </section>
    );
  }

  return (
    <section className="tab-area is-score" aria-label={t("tab.label")}>
      {heading !== null && heading.songId === songId && heading.text !== "" && (
        <h1 className="tab-title" title={heading.text}>
          {heading.text}
        </h1>
      )}
      {weakNotice !== null && weakNotice.songId === songId && (
        <p className="tab-notice" role="status">
          {t(weakNotice.key)}
        </p>
      )}
      <div className="tab-stage" ref={stageRef}>
        <TabView
          songId={songId}
          onLayout={(next) => {
            setLayout({ ...next, songId });
          }}
          onScoreReady={(score) => {
            setHeading({ songId, text: score.artist === "" ? score.title : `${score.artist} - ${score.title}` });
            onScoreReady?.(songId, score);
          }}
          onBeatClick={(tick) => {
            if (playback !== null) {
              onSeek(tickToTime(playback.beatMap, tick));
            }
          }}
        />
        <div className="tab-cursor" ref={cursorRef} aria-hidden="true" />
      </div>
    </section>
  );
}
