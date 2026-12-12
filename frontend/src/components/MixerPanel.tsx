import { useState } from "react";
import { TRACK_NAMES, type TrackName } from "../audio/gains";
import { type MessageKey, t } from "../i18n/t";
import type { MixerAction, MixerState } from "../mixer/mixerReducer";

const TRACK_LABEL: Record<TrackName, MessageKey> = {
  guitar: "mixer.track.guitar",
  vocals: "mixer.track.vocals",
  bass: "mixer.track.bass",
  drums: "mixer.track.drums",
  rest: "mixer.track.rest",
  click: "mixer.track.click",
};

export interface MixerPanelProps {
  /** Current state of every track. */
  tracks: MixerState;
  /** Called with the action for each change the user makes. */
  onAction: (action: MixerAction) => void;
}

/** Right-hand mixer, collapsible. Controlled: the state and the changes come from the owner. */
export function MixerPanel({ tracks, onAction }: MixerPanelProps) {
  const [open, setOpen] = useState(true);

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
        {TRACK_NAMES.map((track) => {
          const name = t(TRACK_LABEL[track]);
          const state = tracks[track];
          return (
            <div className="mixer-track" key={track}>
              <span className="mixer-track-name">{name}</span>
              <button
                type="button"
                aria-pressed={state.mute}
                aria-label={t("mixer.muteAria", { track: name })}
                onClick={() => {
                  onAction({ type: "toggleMute", track });
                }}
              >
                {t("mixer.mute")}
              </button>
              <button
                type="button"
                aria-pressed={state.solo}
                aria-label={t("mixer.soloAria", { track: name })}
                onClick={() => {
                  onAction({ type: "toggleSolo", track });
                }}
              >
                {t("mixer.solo")}
              </button>
              <input
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={state.vol}
                aria-label={t("mixer.volumeAria", { track: name })}
                onChange={(event) => {
                  onAction({ type: "setVolume", track, vol: Number(event.currentTarget.value) });
                }}
              />
            </div>
          );
        })}
      </div>
    </aside>
  );
}
