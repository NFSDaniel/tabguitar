import { beforeAll, describe, expect, it } from "vitest";
import {
  ALL_SHORTCUT_ACTIONS,
  isEditableTarget,
  nextSpeed,
  shortcutActionFor,
  SHORTCUT_CODES,
  SHORTCUT_DESCRIPTIONS,
  SHORTCUT_REQUIRES_SHIFT,
  TRANSPORT_ACTIONS,
  SEEK_ACTIONS,
  NAVIGATION_ACTIONS,
} from "./shortcuts";

function key(
  code: string,
  modifiers: Partial<Pick<KeyboardEvent, "code" | "ctrlKey" | "altKey" | "metaKey" | "shiftKey">> = {},
) {
  return { key: "", code, ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, ...modifiers };
}

describe("shortcutActionFor", () => {
  // Transport actions
  it("maps Space to playPause", () => {
    expect(shortcutActionFor(key("Space"), document.body)).toBe("playPause");
  });

  it("maps BracketLeft to speedDown", () => {
    expect(shortcutActionFor(key("BracketLeft"), document.body)).toBe("speedDown");
  });

  it("maps BracketRight to speedUp", () => {
    expect(shortcutActionFor(key("BracketRight"), document.body)).toBe("speedUp");
  });

  // Seek actions
  it("maps ArrowLeft to seekBackward", () => {
    expect(shortcutActionFor(key("ArrowLeft"), document.body)).toBe("seekBackward");
  });

  it("maps ArrowRight to seekForward", () => {
    expect(shortcutActionFor(key("ArrowRight"), document.body)).toBe("seekForward");
  });

  // Navigation actions (require Shift)
  it("maps PageUp to pageUp", () => {
    expect(shortcutActionFor(key("PageUp"), document.body)).toBe("pageUp");
  });

  it("maps PageDown to pageDown", () => {
    expect(shortcutActionFor(key("PageDown"), document.body)).toBe("pageDown");
  });

  it("maps Home to home", () => {
    expect(shortcutActionFor(key("Home"), document.body)).toBe("home");
  });

  it("maps End to end", () => {
    expect(shortcutActionFor(key("End"), document.body)).toBe("end");
  });

  it("maps Shift+ArrowUp to shiftArrowUp", () => {
    expect(shortcutActionFor(key("ArrowUp", { shiftKey: true }), document.body)).toBe("shiftArrowUp");
  });

  it("maps Shift+ArrowDown to shiftArrowDown", () => {
    expect(shortcutActionFor(key("ArrowDown", { shiftKey: true }), document.body)).toBe("shiftArrowDown");
  });

  it("maps Shift+ArrowLeft to shiftArrowLeft", () => {
    expect(shortcutActionFor(key("ArrowLeft", { shiftKey: true }), document.body)).toBe("shiftArrowLeft");
  });

  it("maps Shift+ArrowRight to shiftArrowRight", () => {
    expect(shortcutActionFor(key("ArrowRight", { shiftKey: true }), document.body)).toBe("shiftArrowRight");
  });

  // ArrowLeft/Right WITHOUT Shift are seek, not navigation
  it("maps ArrowLeft without Shift to seekBackward (not navigation)", () => {
    expect(shortcutActionFor(key("ArrowLeft", { shiftKey: false }), document.body)).toBe("seekBackward");
  });

  it("maps ArrowRight without Shift to seekForward (not navigation)", () => {
    expect(shortcutActionFor(key("ArrowRight", { shiftKey: false }), document.body)).toBe("seekForward");
  });

  // ArrowUp/Down without Shift are not handled
  it("does not map ArrowUp without Shift to any action", () => {
    expect(shortcutActionFor(key("ArrowUp", { shiftKey: false }), document.body)).toBeNull();
  });

  it("does not map ArrowDown without Shift to any action", () => {
    expect(shortcutActionFor(key("ArrowDown", { shiftKey: false }), document.body)).toBeNull();
  });

  // Fallback to physical keys on other layouts (Romanian: ă and î)
  it("falls back to physical bracket keys on other layouts", () => {
    expect(shortcutActionFor(key("ă", { code: "BracketLeft" }), document.body)).toBe("speedDown");
    expect(shortcutActionFor(key("î", { code: "BracketRight" }), document.body)).toBe("speedUp");
    expect(shortcutActionFor(key("Unidentified", { code: "Space" }), document.body)).toBe("playPause");
  });

  it("ignores other keys", () => {
    expect(shortcutActionFor(key("a"), document.body)).toBeNull();
    expect(shortcutActionFor(key("Enter"), document.body)).toBeNull();
    expect(shortcutActionFor(key("a", { code: "KeyA" }), document.body)).toBeNull();
  });

  it("ignores the keys when Ctrl, Alt or Meta is held", () => {
    expect(shortcutActionFor(key("Space", { ctrlKey: true }), document.body)).toBeNull();
    expect(shortcutActionFor(key("BracketLeft", { altKey: true }), document.body)).toBeNull();
    expect(shortcutActionFor(key("BracketRight", { metaKey: true }), document.body)).toBeNull();
    expect(shortcutActionFor(key("PageUp", { ctrlKey: true }), document.body)).toBeNull();
    expect(shortcutActionFor(key("ArrowUp", { shiftKey: true, altKey: true }), document.body)).toBeNull();
  });

  it("ignores the keys while typing in a field", () => {
    const input = document.createElement("input");
    const textarea = document.createElement("textarea");
    const select = document.createElement("select");
    const editable = document.createElement("div");
    editable.setAttribute("contenteditable", "true");
    const child = document.createElement("span");
    editable.append(child);
    for (const target of [input, textarea, select, child]) {
      expect(shortcutActionFor(key("Space"), target)).toBeNull();
      expect(shortcutActionFor(key("BracketLeft"), target)).toBeNull();
      expect(shortcutActionFor(key("PageUp"), target)).toBeNull();
      expect(shortcutActionFor(key("ArrowUp", { shiftKey: true }), target)).toBeNull();
    }
  });

  it("treats a button as a valid target", () => {
    const button = document.createElement("button");
    expect(shortcutActionFor(key("Space"), button)).toBe("playPause");
    expect(shortcutActionFor(key("PageUp"), button)).toBe("pageUp");
    expect(isEditableTarget(null)).toBe(false);
  });

  it("Shift+ArrowLeft/Right are navigation (suspend auto-scroll), not seek", () => {
    // With Shift: navigation actions
    expect(shortcutActionFor(key("ArrowLeft", { shiftKey: true }), document.body)).toBe("shiftArrowLeft");
    expect(shortcutActionFor(key("ArrowRight", { shiftKey: true }), document.body)).toBe("shiftArrowRight");
    // Without Shift: seek actions
    expect(shortcutActionFor(key("ArrowLeft", { shiftKey: false }), document.body)).toBe("seekBackward");
    expect(shortcutActionFor(key("ArrowRight", { shiftKey: false }), document.body)).toBe("seekForward");
  });
});

describe("transportActionFor (backward compatibility)", () => {
  // Re-exported from transportKeys.ts
  let transportActionFor: typeof import("./transportKeys").transportActionFor;
  beforeAll(async () => {
    const mod = await import("./transportKeys");
    transportActionFor = mod.transportActionFor;
  });

  it("maps Space, [ and ] to the transport actions", () => {
    expect(transportActionFor({ key: " ", code: "", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBe("toggle");
    expect(transportActionFor({ key: "[", code: "", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBe("slower");
    expect(transportActionFor({ key: "]", code: "", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBe("faster");
  });

  it("falls back to the physical bracket keys on other layouts (Romanian: ă and î)", () => {
    expect(transportActionFor({ key: "ă", code: "BracketLeft", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBe("slower");
    expect(transportActionFor({ key: "î", code: "BracketRight", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBe("faster");
    expect(transportActionFor({ key: "Unidentified", code: "Space", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBe("toggle");
    expect(transportActionFor({ key: "ă", code: "BracketLeft", ctrlKey: true, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBeNull();
  });

  it("ignores other keys", () => {
    expect(transportActionFor({ key: "a", code: "", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBeNull();
    expect(transportActionFor({ key: "Enter", code: "", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBeNull();
    expect(transportActionFor({ key: "a", code: "KeyA", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBeNull();
  });

  it("ignores the keys when Ctrl, Alt or Meta is held", () => {
    expect(transportActionFor({ key: " ", code: "", ctrlKey: true, altKey: false, metaKey: false, shiftKey: false }, document.body)).toBeNull();
    expect(transportActionFor({ key: "[", code: "", ctrlKey: false, altKey: true, metaKey: false, shiftKey: false }, document.body)).toBeNull();
    expect(transportActionFor({ key: "]", code: "", ctrlKey: false, altKey: false, metaKey: true, shiftKey: false }, document.body)).toBeNull();
  });

  it("ignores the keys while typing in a field", () => {
    const input = document.createElement("input");
    const textarea = document.createElement("textarea");
    const select = document.createElement("select");
    const editable = document.createElement("div");
    editable.setAttribute("contenteditable", "true");
    const child = document.createElement("span");
    editable.append(child);
    for (const target of [input, textarea, select, child]) {
      expect(transportActionFor({ key: " ", code: "", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, target)).toBeNull();
    }
  });

  it("treats a button as a valid target", () => {
    const button = document.createElement("button");
    expect(transportActionFor({ key: " ", code: "", ctrlKey: false, altKey: false, metaKey: false, shiftKey: false }, button)).toBe("toggle");
    expect(isEditableTarget(null)).toBe(false);
  });
});

describe("nextSpeed", () => {
  it("steps through 0.5, 0.75, 1 and clamps at the ends", () => {
    expect(nextSpeed(1, "slower")).toBe(0.75);
    expect(nextSpeed(0.75, "slower")).toBe(0.5);
    expect(nextSpeed(0.5, "slower")).toBe(0.5);
    expect(nextSpeed(0.5, "faster")).toBe(0.75);
    expect(nextSpeed(0.75, "faster")).toBe(1);
    expect(nextSpeed(1, "faster")).toBe(1);
  });

  it("moves a speed that is not in the list to its neighbour", () => {
    expect(nextSpeed(0.9, "slower")).toBe(0.75);
    expect(nextSpeed(0.9, "faster")).toBe(1);
  });
});

describe("Shortcut completeness (bidirectional assertion)", () => {
  it("every action in ALL_SHORTCUT_ACTIONS has a description", () => {
    for (const action of ALL_SHORTCUT_ACTIONS) {
      expect(SHORTCUT_DESCRIPTIONS[action]).toBeDefined();
      expect(SHORTCUT_DESCRIPTIONS[action].length).toBeGreaterThan(0);
    }
  });

  it("every action in ALL_SHORTCUT_ACTIONS has key codes", () => {
    for (const action of ALL_SHORTCUT_ACTIONS) {
      expect(SHORTCUT_CODES[action]).toBeDefined();
      expect(SHORTCUT_CODES[action].length).toBeGreaterThan(0);
    }
  });

  it("every action with a description has an entry in ALL_SHORTCUT_ACTIONS", () => {
    const describedActions = Object.keys(SHORTCUT_DESCRIPTIONS) as Array<keyof typeof SHORTCUT_DESCRIPTIONS>;
    for (const action of describedActions) {
      expect(ALL_SHORTCUT_ACTIONS).toContain(action);
    }
  });

  it("every action with key codes has an entry in ALL_SHORTCUT_ACTIONS", () => {
    const codedActions = Object.keys(SHORTCUT_CODES) as Array<keyof typeof SHORTCUT_CODES>;
    for (const action of codedActions) {
      expect(ALL_SHORTCUT_ACTIONS).toContain(action);
    }
  });

  it("TRANSPORT_ACTIONS, SEEK_ACTIONS, NAVIGATION_ACTIONS partition the shortcut actions (except escape)", () => {
    const categorized = new Set([...TRANSPORT_ACTIONS, ...SEEK_ACTIONS, ...NAVIGATION_ACTIONS, "escape"]);
    for (const action of ALL_SHORTCUT_ACTIONS) {
      expect(categorized.has(action)).toBe(true);
    }
    // No overlap between categories
    for (const action of TRANSPORT_ACTIONS) {
      expect(SEEK_ACTIONS.has(action)).toBe(false);
      expect(NAVIGATION_ACTIONS.has(action)).toBe(false);
    }
    for (const action of SEEK_ACTIONS) {
      expect(NAVIGATION_ACTIONS.has(action)).toBe(false);
    }
  });

  it("SHORTCUT_REQUIRES_SHIFT matches exactly the navigation shift+arrow actions", () => {
    expect(SHORTCUT_REQUIRES_SHIFT.has("shiftArrowUp")).toBe(true);
    expect(SHORTCUT_REQUIRES_SHIFT.has("shiftArrowDown")).toBe(true);
    expect(SHORTCUT_REQUIRES_SHIFT.has("shiftArrowLeft")).toBe(true);
    expect(SHORTCUT_REQUIRES_SHIFT.has("shiftArrowRight")).toBe(true);
    // Transport and seek actions should not require shift
    expect(SHORTCUT_REQUIRES_SHIFT.has("playPause")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("speedDown")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("speedUp")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("seekBackward")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("seekForward")).toBe(false);
    // Other navigation actions should not require shift
    expect(SHORTCUT_REQUIRES_SHIFT.has("pageUp")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("pageDown")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("home")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("end")).toBe(false);
    expect(SHORTCUT_REQUIRES_SHIFT.has("escape")).toBe(false);
  });
});