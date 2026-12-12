// Keyboard shortcuts of the player (plan §4.8): Space toggles play, [ and ] change the speed.
import { SPEEDS, type Speed } from "../audio/clock";

export type TransportAction = "toggle" | "slower" | "faster";

/** The keys an input element takes for itself, so the shortcuts must not react to them. */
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

/** Physical keys, for layouts where the bracket keys type other characters (e.g. Romanian: ă and î). */
const ACTION_BY_CODE: Readonly<Record<string, TransportAction>> = {
  Space: "toggle",
  BracketLeft: "slower",
  BracketRight: "faster",
};

/**
 * The transport action for a key press, or null. The typed character decides first, then the physical
 * key. Ignored when the focus is in an editable field, or when Ctrl, Alt or Meta is held (those belong
 * to the browser and the system).
 */
export function transportActionFor(
  event: Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "altKey" | "metaKey">,
  target: EventTarget | null,
): TransportAction | null {
  if (event.ctrlKey || event.altKey || event.metaKey || isEditableTarget(target)) {
    return null;
  }
  switch (event.key) {
    case " ":
      return "toggle";
    case "[":
      return "slower";
    case "]":
      return "faster";
    default:
      return ACTION_BY_CODE[event.code] ?? null;
  }
}

/**
 * The next speed from the list (0.5, 0.75, 1) in one direction, clamped at the ends. A speed that is
 * not in the list moves to the nearest one in that direction.
 */
export function nextSpeed(current: number, direction: "slower" | "faster"): Speed {
  // Literal tuple indices are typed without undefined, unlike a computed index.
  const slowest = SPEEDS[0];
  const fastest = SPEEDS[2];
  if (direction === "faster") {
    return SPEEDS.find((speed) => speed > current) ?? fastest;
  }
  const slower = SPEEDS.filter((speed) => speed < current);
  return slower.at(-1) ?? slowest;
}
