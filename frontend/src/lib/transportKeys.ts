// Keyboard shortcuts of the player (plan §4.8): Space toggles play, [ and ] change the speed.
// Re-exports from the unified shortcuts module.
import {
  isEditableTarget,
  nextSpeed,
  shortcutActionFor,
  TRANSPORT_ACTIONS,
} from "./shortcuts";

export type TransportAction = "toggle" | "slower" | "faster";

/** Map from transport shortcut action to transport action. */
type TransportActionKey = "playPause" | "speedDown" | "speedUp";
const TRANSPORT_ACTION_MAP: Readonly<Record<TransportActionKey, TransportAction>> = {
  playPause: "toggle",
  speedDown: "slower",
  speedUp: "faster",
} as const;

/**
 * The transport action for a key press, or null. The typed character decides first, then the physical
 * key. Ignored when the focus is in an editable field, or when Ctrl, Alt or Meta is held (those belong
 * to the browser and the system).
 */
export function transportActionFor(
  event: Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "altKey" | "metaKey" | "shiftKey">,
  target: EventTarget | null,
): TransportAction | null {
  const action = shortcutActionFor(event, target);
  if (action === null || !TRANSPORT_ACTIONS.has(action)) {
    return null;
  }
  // action is guaranteed to be one of the transport actions here
  return TRANSPORT_ACTION_MAP[action as TransportActionKey];
}

// Re-export for backward compatibility
export { isEditableTarget, nextSpeed };
