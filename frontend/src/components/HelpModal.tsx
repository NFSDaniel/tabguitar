import { useState } from "react";
import { type ApiClient } from "../api/client";
import { formatDiagnostics } from "../help/diagnostics";
import { type MessageKey, t } from "../i18n/t";
import { Modal } from "./Modal";
import {
  SHORTCUT_DESCRIPTIONS,
  TRANSPORT_ACTIONS,
  SEEK_ACTIONS,
  NAVIGATION_ACTIONS,
  type ShortcutAction,
} from "../lib/shortcuts";

const TIPS: readonly MessageKey[] = [
  "help.tip.import",
  "help.tip.playback",
  "help.tip.seek",
  "help.tip.mixer",
  "help.tip.latency",
  "help.tip.export",
];

/** Shortcut groups for display in Help. */
interface ShortcutGroup {
  title: MessageKey;
  actions: readonly ShortcutAction[];
}

const SHORTCUT_GROUPS: readonly ShortcutGroup[] = [
  { title: "help.shortcuts.transport", actions: [...TRANSPORT_ACTIONS] },
  { title: "help.shortcuts.seek", actions: [...SEEK_ACTIONS] },
  { title: "help.shortcuts.navigation", actions: [...NAVIGATION_ACTIONS] },
  { title: "help.shortcuts.other", actions: ["escape"] },
];

export interface HelpModalProps {
  client: ApiClient;
  onClose: () => void;
}

/** Short usage tips, keyboard shortcuts, and the button that copies the diagnostics for a bug report. */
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
        <ul className="help-tips" data-testid="help-tips-list">
          {TIPS.map((key) => (
            <li key={key}>{t(key)}</li>
          ))}
        </ul>
        <section className="help-shortcuts" aria-labelledby="shortcuts-heading">
          <h2 id="shortcuts-heading" className="help-section-title">
            {t("help.shortcuts.title")}
          </h2>
          {SHORTCUT_GROUPS.map((group) => (
            <div key={group.title} className="help-shortcut-group">
              <h3 className="help-group-title">{t(group.title)}</h3>
              <ul className="help-shortcut-list">
                {group.actions.map((action) => (
                  <li key={action} className="help-shortcut-item">
                    <kbd className="help-shortcut-key">{t(SHORTCUT_DESCRIPTIONS[action] as MessageKey)}</kbd>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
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