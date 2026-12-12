import { en } from "./en";

/** Keys of the English message catalogue. */
export type MessageKey = keyof typeof en;

/**
 * Return the English text for a key, replacing each `{name}` placeholder with `vars[name]`.
 * Placeholders without a value are left as they are.
 */
export function t(key: MessageKey, vars?: Record<string, string | number>): string {
  const template: string = en[key];
  if (vars === undefined) {
    return template;
  }
  return template.replace(/\{(\w+)\}/g, (match: string, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : match,
  );
}
