import { useState } from "react";
import { type ApiClient } from "../api/client";
import { formatDiagnostics } from "../help/diagnostics";
import { type MessageKey, t } from "../i18n/t";
import { Modal } from "./Modal";

const TIPS: readonly MessageKey[] = [
  "help.tip.import",
  "help.tip.playback",
  "help.tip.seek",
  "help.tip.mixer",
  "help.tip.latency",
  "help.tip.export",
];

export interface HelpModalProps {
  client: ApiClient;
  onClose: () => void;
}

/** Short usage tips and the button that copies the diagnostics for a bug report. */
export function HelpModal({ client, onClose }: HelpModalProps) {
  const [status, setStatus] = useState<MessageKey | null>(null);

  const copyDiagnostics = () => {
    setStatus(null);
    client
      .getDiagnostics()
      .then((diagnostics) => navigator.clipboard.writeText(formatDiagnostics(diagnostics)))
      .then(
        () => {
          setStatus("help.copied");
        },
        () => {
          setStatus("help.copyFailed");
        },
      );
  };

  return (
    <Modal title={t("help.title")} onClose={onClose}>
      <div className="modal-body">
        <ul className="help-tips">
          {TIPS.map((key) => (
            <li key={key}>{t(key)}</li>
          ))}
        </ul>
        <div className="help-diagnostics">
          <button type="button" onClick={copyDiagnostics}>
            {t("help.copyDiagnostics")}
          </button>
          {status !== null && <p role="status">{t(status)}</p>}
        </div>
        <div className="modal-actions">
          <button type="button" onClick={onClose}>
            {t("common.close")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
