import { useState } from "react";
import { type MessageKey, t } from "../i18n/t";

export const TRACK_IDS = ["guitar", "vocals", "bass", "drums", "rest", "click"] as const;
export type TrackId = (typeof TRACK_IDS)[number];

const TRACK_LABEL: Record<TrackId, MessageKey> = {
  guitar: "mixer.track.guitar",
  vocals: "mixer.track.vocals",
  bass: "mixer.track.bass",
  drums: "mixer.track.drums",
  rest: "mixer.track.rest",
  click: "mixer.track.click",
};

interface TrackState {
  muted: boolean;
  soloed: boolean;
  /** 0 to 1. */
  volume: number;
}

/** The click track starts muted (plan §2). */
function initialTracks(): Record<TrackId, TrackState> {
  return {
    guitar: { muted: false, soloed: false, volume: 1 },
    vocals: { muted: false, soloed: false, volume: 1 },
    bass: { muted: false, soloed: false, volume: 1 },
    drums: { muted: false, soloed: false, volume: 1 },
    rest: { muted: false, soloed: false, volume: 1 },
    click: { muted: true, soloed: false, volume: 1 },
  };
}

/**
 * Right-hand mixer, collapsible. The rows are placeholders: the state lives in this component
 * only and is not sent to the audio engine yet (Step 28 wires it).
 */
export function MixerPanel() {
  const [open, setOpen] = useState(true);
  const [tracks, setTracks] = useState<Record<TrackId, TrackState>>(initialTracks);

  function update(id: TrackId, change: Partial<TrackState>) {
    setTracks((previous) => ({ ...previous, [id]: { ...previous[id], ...change } }));
  }

  const toggleLabel = open ? t("mixer.collapse") : t("mixer.expand");

  return (
    <aside className={open ? "mixer" : "mixer is-collapsed"} aria-label={t("mixer.title")}>
      <div className="mixer-header">
        {open && <h2 className="mixer-title">{t("mixer.title")}</h2>}
        <button
          type="button"
          aria-expanded={open}
          aria-controls="mixer-tracks"
          aria-label={toggleLabel}
          title={toggleLabel}
          onClick={() => {
            setOpen((value) => !value);
          }}
        >
          <svg className="mixer-chevron" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" focusable="false">
            <path d="M4 2.5 8 6l-4 3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>

      <div id="mixer-tracks" hidden={!open}>
        {TRACK_IDS.map((id) => {
          const name = t(TRACK_LABEL[id]);
          const state = tracks[id];
          return (
            <div className="mixer-track" key={id}>
              <span className="mixer-track-name">{name}</span>
              <button
                type="button"
                aria-pressed={state.muted}
                aria-label={t("mixer.muteAria", { track: name })}
                onClick={() => {
                  update(id, { muted: !state.muted });
                }}
              >
                {t("mixer.mute")}
              </button>
              <button
                type="button"
                aria-pressed={state.soloed}
                aria-label={t("mixer.soloAria", { track: name })}
                onClick={() => {
                  update(id, { soloed: !state.soloed });
                }}
              >
                {t("mixer.solo")}
              </button>
              <input
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={state.volume}
                aria-label={t("mixer.volumeAria", { track: name })}
                onChange={(event) => {
                  update(id, { volume: Number(event.currentTarget.value) });
                }}
              />
            </div>
          );
        })}
      </div>
    </aside>
  );
}
