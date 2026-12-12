import { type SyntheticEvent, useCallback, useEffect, useRef, useState } from "react";
import { type ApiClient, type Settings, type TuningId } from "../api/client";
import { type MessageKey, t } from "../i18n/t";
import { LATENCY_MAX_MS, LATENCY_MIN_MS, parseLatency } from "../settings/latency";
import { type ClickContext, type Metronome, createBrowserClickContext, createMetronome } from "../settings/metronome";
import { TUNINGS, tuningLabelKey, tuningOrDefault } from "../settings/tuning";
import { Modal } from "./Modal";

type LoadState = { readonly kind: "loading" } | { readonly kind: "ready" } | { readonly kind: "error" };

export interface SettingsModalProps {
  client: ApiClient;
  /** Called with the saved settings. The caller applies them and closes this dialog. */
  onSaved: (settings: Settings) => void;
  onClose: () => void;
  /** Audio context for the calibration click; defaults to the browser's AudioContext. */
  createClickContext?: () => ClickContext;
}

interface RunningClick {
  readonly metronome: Metronome;
  readonly context: ClickContext;
}

/** Latency offset, default tuning and the calibration click. */
export function SettingsModal({
  client,
  onSaved,
  onClose,
  createClickContext = createBrowserClickContext,
}: SettingsModalProps) {
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });
  const [latencyText, setLatencyText] = useState("0");
  const [tuning, setTuning] = useState<TuningId>("standard");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<MessageKey | null>(null);
  const [clicking, setClicking] = useState(false);
  const runningRef = useRef<RunningClick | null>(null);

  useEffect(() => {
    let active = true;
    client.getSettings().then(
      (settings) => {
        if (!active) {
          return;
        }
        setLatencyText(String(settings.latency_offset_ms));
        setTuning(tuningOrDefault(settings.default_tuning));
        setLoad({ kind: "ready" });
      },
      () => {
        if (active) {
          setLoad({ kind: "error" });
        }
      },
    );
    return () => {
      active = false;
    };
  }, [client]);

  const stopClick = useCallback(() => {
    const running = runningRef.current;
    runningRef.current = null;
    if (running !== null) {
      running.metronome.stop();
      running.context.close().catch(() => {
        // The context is discarded either way.
      });
    }
    setClicking(false);
  }, []);

  // A click that is still playing must not outlive the dialog.
  useEffect(() => stopClick, [stopClick]);

  const toggleClick = () => {
    if (runningRef.current !== null) {
      stopClick();
      return;
    }
    let context: ClickContext;
    try {
      context = createClickContext();
    } catch {
      setMessage("settings.calibrateUnavailable");
      return;
    }
    const metronome = createMetronome(context);
    metronome.start();
    runningRef.current = { metronome, context };
    setClicking(true);
  };

  const close = () => {
    stopClick();
    onClose();
  };

  const save = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    const latency = parseLatency(latencyText);
    if (latency === null) {
      setMessage("settings.latencyInvalid");
      return;
    }
    setSaving(true);
    setMessage(null);
    client.putSettings({ latency_offset_ms: latency, default_tuning: tuning }).then(
      (saved) => {
        stopClick();
        onSaved(saved);
      },
      () => {
        setSaving(false);
        setMessage("settings.saveFailed");
      },
    );
  };

  const sliderValue = parseLatency(latencyText) ?? 0;

  return (
    <Modal title={t("settings.title")} onClose={close} escapeCloses={!saving}>
      {load.kind === "loading" && <p role="status">{t("settings.loading")}</p>}
      {load.kind === "error" && (
        <p className="modal-alert" role="alert">
          {t("settings.loadFailed")}
        </p>
      )}
      {load.kind === "ready" && (
        // noValidate: out-of-range latency is clamped by the code, not refused by the browser.
        <form className="modal-form" onSubmit={save} noValidate>
          <label className="field">
            <span>{t("settings.latency")}</span>
            <input
              type="range"
              min={LATENCY_MIN_MS}
              max={LATENCY_MAX_MS}
              step={1}
              value={sliderValue}
              onChange={(event) => {
                setLatencyText(event.currentTarget.value);
              }}
            />
          </label>
          <div className="latency-row">
            <input
              type="number"
              className="latency-number"
              aria-label={t("settings.latencyInput")}
              min={LATENCY_MIN_MS}
              max={LATENCY_MAX_MS}
              step={1}
              value={latencyText}
              onChange={(event) => {
                setLatencyText(event.currentTarget.value);
              }}
            />
            <span className="modal-meta">{t("settings.latencyUnit")}</span>
          </div>
          <p className="modal-meta">{t("settings.latencyHint")}</p>

          <label className="field">
            <span>{t("settings.tuning")}</span>
            <select
              value={tuning}
              onChange={(event) => {
                setTuning(tuningOrDefault(event.currentTarget.value));
              }}
            >
              {TUNINGS.map((value) => (
                <option key={value} value={value}>
                  {t(tuningLabelKey(value))}
                </option>
              ))}
            </select>
          </label>

          <div className="calibration">
            <h3 className="calibration-title">{t("settings.calibrationTitle")}</h3>
            <p className="modal-meta">{t("settings.calibrateHint")}</p>
            <button type="button" onClick={toggleClick}>
              {clicking ? t("settings.calibrateStop") : t("settings.calibrate")}
            </button>
          </div>

          {message !== null && (
            <p className="modal-alert" role="alert">
              {t(message)}
            </p>
          )}

          <div className="modal-actions">
            <button type="button" onClick={close}>
              {t("common.cancel")}
            </button>
            <button type="submit" className="modal-primary" disabled={saving}>
              {t("common.save")}
            </button>
          </div>
        </form>
      )}
    </Modal>
  );
}
