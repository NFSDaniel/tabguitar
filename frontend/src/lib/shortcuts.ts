// Single source of truth for all keyboard shortcuts (plan §4.8, §5 Step 49).
// This module is imported by transportKeys, auto-scroll, and Help to keep them in sync.

import { SPEEDS, type Speed } from "../audio/clock";

/** All actions that have a keyboard shortcut. */
export type ShortcutAction =
  /** Transport actions */
  | "playPause"
  | "speedDown"
  | "speedUp"
  /** Seek actions (left/right arrows) */
  | "seekBackward"
  | "seekForward"
  /** Navigation actions that suspend auto-scroll */
  | "pageUp"
  | "pageDown"
  | "home"
  | "end"
  | "shiftArrowUp"
  | "shiftArrowDown"
  | "shiftArrowLeft"
  | "shiftArrowRight"
  /** Modal/dialog actions */
  | "escape";

/** Human-readable description for each action, used in Help. The key matches the i18n key suffix. */
export const SHORTCUT_DESCRIPTIONS: Readonly<Record<ShortcutAction, string>> = {
  playPause: "help.shortcut.playPause",
  speedDown: "help.shortcut.speedDown",
  speedUp: "help.shortcut.speedUp",
  seekBackward: "help.shortcut.seekBackward",
  seekForward: "help.shortcut.seekForward",
  pageUp: "help.shortcut.pageUp",
  pageDown: "help.shortcut.pageDown",
  home: "help.shortcut.home",
  end: "help.shortcut.end",
  shiftArrowUp: "help.shortcut.shiftArrowUp",
  shiftArrowDown: "help.shortcut.shiftArrowDown",
  shiftArrowLeft: "help.shortcut.shiftArrowLeft",
  shiftArrowRight: "help.shortcut.shiftArrowRight",
  escape: "help.shortcut.escape",
} as const;

/** Physical key codes that trigger each action. Used for layout-independent matching. */
export const SHORTCUT_CODES: Readonly<Record<ShortcutAction, readonly string[]>> = {
  playPause: ["Space"],
  speedDown: ["BracketLeft"],
  speedUp: ["BracketRight"],
  seekBackward: ["ArrowLeft"],
  seekForward: ["ArrowRight"],
  pageUp: ["PageUp"],
  pageDown: ["PageDown"],
  home: ["Home"],
  end: ["End"],
  shiftArrowUp: ["ArrowUp"],
  shiftArrowDown: ["ArrowDown"],
  shiftArrowLeft: ["ArrowLeft"],
  shiftArrowRight: ["ArrowRight"],
  escape: ["Escape"],
} as const;

/** Keys that require Shift to be held (for the shift+arrow navigation actions). */
export const SHORTCUT_REQUIRES_SHIFT: ReadonlySet<ShortcutAction> = new Set([
  "shiftArrowUp",
  "shiftArrowDown",
  "shiftArrowLeft",
  "shiftArrowRight",
]);

/** Keys that are handled by the transport (play/pause, speed). */
export const TRANSPORT_ACTIONS: ReadonlySet<ShortcutAction> = new Set([
  "playPause",
  "speedDown",
  "speedUp",
]);

/** Keys that are handled by seek (left/right arrows without Shift). */
export const SEEK_ACTIONS: ReadonlySet<ShortcutAction> = new Set([
  "seekBackward",
  "seekForward",
]);

/** Keys that suspend auto-scroll (navigation keys). */
export const NAVIGATION_ACTIONS: ReadonlySet<ShortcutAction> = new Set([
  "pageUp",
  "pageDown",
  "home",
  "end",
  "shiftArrowUp",
  "shiftArrowDown",
  "shiftArrowLeft",
  "shiftArrowRight",
]);

/** All actions that have a shortcut (for tests to assert completeness). */
export const ALL_SHORTCUT_ACTIONS: ReadonlyArray<ShortcutAction> = [
  "playPause",
  "speedDown",
  "speedUp",
  "seekBackward",
  "seekForward",
  "pageUp",
  "pageDown",
  "home",
  "end",
  "shiftArrowUp",
  "shiftArrowDown",
  "shiftArrowLeft",
  "shiftArrowRight",
  "escape",
] as const;

/** The keys an input element takes for itself, so shortcuts must not react to them. */
const TEXT_TARGETS = new Set(["INPUT", "TEXTAREA", "SELECT"]);

/** True for form fields and anything that is editable. */
export function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  if (TEXT_TARGETS.has(target.tagName)) {
    return true;
  }
  return target.closest('[contenteditable]:not([contenteditable="false"])') !== null;
}

/**
 * Find the shortcut action for a keyboard event, or null if none matches.
 * Ignored when focus is in an editable field, or when Ctrl, Alt, or Meta is held.
 * Checks event.key first for transport actions (Space, [, ]), then event.code for physical keys.
 */
export function shortcutActionFor(
  event: Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "altKey" | "metaKey" | "shiftKey">,
  target: EventTarget | null,
): ShortcutAction | null {
  if (event.ctrlKey || event.altKey || event.metaKey || isEditableTarget(target)) {
    return null;
  }

  // Check event.key first for transport actions (matches original transportActionFor behavior)
  if (event.key === " ") {
    return "playPause";
  }
  if (event.key === "[") {
    return "speedDown";
  }
  if (event.key === "]") {
    return "speedUp";
  }

  // Check each action's codes
  for (const action of ALL_SHORTCUT_ACTIONS) {
    const codes = SHORTCUT_CODES[action];
    if (codes.includes(event.code)) {
      // For shift+arrow actions, require Shift to be held
      if (SHORTCUT_REQUIRES_SHIFT.has(action)) {
        if (!event.shiftKey) {
          continue;
        }
      } else {
        // For non-shift actions, Shift must NOT be held (otherwise it's a different action)
        if (event.shiftKey) {
          continue;
        }
      }
      return action;
    }
  }
  return null;
}

/**
 * The next speed from the list (0.5, 0.75, 1) in one direction, clamped at the ends.
 * A speed not in the list moves to the nearest one in that direction.
 */
export function nextSpeed(current: number, direction: "slower" | "faster"): Speed {
  const slowest = SPEEDS[0];
  const fastest = SPEEDS[2];
  if (direction === "faster") {
    return SPEEDS.find((speed) => speed > current) ?? fastest;
  }
  const slower = SPEEDS.filter((speed) => speed < current);
  return slower.at(-1) ?? slowest;
}
