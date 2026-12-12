import { t } from "../i18n/t";

/** Centre of the window: the TAB, full width. Placeholder until the alphaTab view (Step 27). */
export function TabArea() {
  return (
    <section className="tab-area" aria-label={t("tab.label")}>
      <p className="tab-placeholder">{t("tab.placeholder")}</p>
    </section>
  );
}
