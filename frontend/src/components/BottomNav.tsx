import { type MessageKey, t } from "../i18n/t";

/** The items of the bottom pill. Each one opens a modal (Import starts the file dialog first). */
export type NavItem = "library" | "import" | "settings" | "help";

const ITEMS: readonly { readonly item: NavItem; readonly key: MessageKey }[] = [
  { item: "library", key: "nav.songs" },
  { item: "import", key: "nav.import" },
  { item: "settings", key: "nav.settings" },
  { item: "help", key: "nav.help" },
];

export interface BottomNavProps {
  /** The item whose modal is open, or null. */
  current: NavItem | null;
  onSelect: (item: NavItem) => void;
}

/** Floating navigation pill at the bottom of the window. */
export function BottomNav({ current, onSelect }: BottomNavProps) {
  return (
    <nav className="bottom-nav" aria-label={t("nav.label")}>
      {ITEMS.map(({ item, key }) => (
        <button
          key={item}
          type="button"
          aria-current={current === item ? "page" : undefined}
          onClick={() => {
            onSelect(item);
          }}
        >
          {t(key)}
        </button>
      ))}
    </nav>
  );
}
