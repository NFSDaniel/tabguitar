import { SPEEDS, type Speed } from "../audio/clock";
import { formatTime } from "../lib/time";
import { t } from "../i18n/t";

export interface TopBarProps {
  playing: boolean;
  /** Current position in seconds. */
  position: number;
  /** Total duration in seconds, 0 when no song is open. */
  duration: number;
  speed: Speed;
  /** False until a song is loaded: play and seek are disabled. */
  ready: boolean;
  onTogglePlay: () => void;
  onSeek: (seconds: number) => void;
  onSpeedChange: (speed: Speed) => void;
  /** False when no score is laid out yet: the export button is disabled. */
  canExport: boolean;
  /** True while the export runs. */
  exporting: boolean;
  onExport: () => void;
}

function PlayIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <path d="M4 2.5v11l9-5.5z" fill="currentColor" />
    </svg>
  );
}

function PauseIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <rect x="3.5" y="2.5" width="3" height="11" fill="currentColor" />
      <rect x="9.5" y="2.5" width="3" height="11" fill="currentColor" />
    </svg>
  );
}

/** Compact transport bar: play/pause, seek with time, speed buttons, and a disabled loop button. */
export function TopBar({
  playing,
  position,
  duration,
  speed,
  ready,
  onTogglePlay,
  onSeek,
  onSpeedChange,
  canExport,
  exporting,
  onExport,
}: TopBarProps) {
  const playLabel = playing ? t("transport.pause") : t("transport.play");
  return (
    <header className="top-bar">
      <button
        type="button"
        className="transport-primary"
        aria-label={playLabel}
        title={playLabel}
        disabled={!ready}
        onClick={onTogglePlay}
      >
        {playing ? <PauseIcon /> : <PlayIcon />}
        <span>{playLabel}</span>
      </button>

      <input
        type="range"
        className="seek"
        aria-label={t("transport.seek")}
        min={0}
        max={duration}
        step={0.01}
        disabled={!ready}
        value={Math.min(position, duration)}
        onChange={(event) => {
          onSeek(Number(event.currentTarget.value));
        }}
      />
      <span className="time">
        {t("transport.time", { current: formatTime(position), total: formatTime(duration) })}
      </span>

      <div className="speed-group" role="group" aria-label={t("transport.speedGroup")}>
        {SPEEDS.map((value) => (
          <button
            key={value}
            type="button"
            aria-pressed={speed === value}
            aria-label={t("transport.speedAria", { value })}
            onClick={() => {
              onSpeedChange(value);
            }}
          >
            {t("transport.speed", { value })}
          </button>
        ))}
      </div>

      <button type="button" className="export-button" disabled={!canExport || exporting} onClick={onExport}>
        {exporting ? t("export.exporting") : t("export.button")}
      </button>

      <button type="button" disabled aria-label={t("transport.loopUnavailable")} title={t("transport.loopUnavailable")}>
        {t("transport.loop")}
      </button>
    </header>
  );
}
