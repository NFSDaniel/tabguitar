import { useState } from "react";
import { type MessageKey, t } from "../i18n/t";

const ITEMS: readonly MessageKey[] = ["nav.songs", "nav.import", "nav.settings", "nav.help"];

/**
 * Floating navigation pill. The views behind the items come in Phase 3; the items only track
 * which one is selected for now.
 */
export function BottomNav() {
  const [current, setCurrent] = useState<MessageKey>("nav.songs");
  return (
    <nav className="bottom-nav" aria-label={t("nav.label")}>
      {ITEMS.map((key) => (
        <button
          key={key}
          type="button"
          aria-current={current === key ? "page" : undefined}
          onClick={() => {
            setCurrent(key);
          }}
        >
          {t(key)}
        </button>
      ))}
    </nav>
  );
}
