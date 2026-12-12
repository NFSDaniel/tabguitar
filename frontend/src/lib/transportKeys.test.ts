import { describe, expect, it } from "vitest";
import { isEditableTarget, nextSpeed, transportActionFor } from "./transportKeys";

function key(value: string, modifiers: Partial<Pick<KeyboardEvent, "code" | "ctrlKey" | "altKey" | "metaKey">> = {}) {
  return { key: value, code: "", ctrlKey: false, altKey: false, metaKey: false, ...modifiers };
}

describe("transportActionFor", () => {
  it("maps Space, [ and ] to the transport actions", () => {
    expect(transportActionFor(key(" "), document.body)).toBe("toggle");
    expect(transportActionFor(key("["), document.body)).toBe("slower");
    expect(transportActionFor(key("]"), document.body)).toBe("faster");
  });

  it("falls back to the physical bracket keys on other layouts (Romanian: ă and î)", () => {
    expect(transportActionFor(key("ă", { code: "BracketLeft" }), document.body)).toBe("slower");
    expect(transportActionFor(key("î", { code: "BracketRight" }), document.body)).toBe("faster");
    expect(transportActionFor(key("Unidentified", { code: "Space" }), document.body)).toBe("toggle");
    expect(transportActionFor(key("ă", { code: "BracketLeft", ctrlKey: true }), document.body)).toBeNull();
  });

  it("ignores other keys", () => {
    expect(transportActionFor(key("a"), document.body)).toBeNull();
    expect(transportActionFor(key("Enter"), document.body)).toBeNull();
    expect(transportActionFor(key("a", { code: "KeyA" }), document.body)).toBeNull();
  });

  it("ignores the keys when Ctrl, Alt or Meta is held", () => {
    expect(transportActionFor(key(" ", { ctrlKey: true }), document.body)).toBeNull();
    expect(transportActionFor(key("[", { altKey: true }), document.body)).toBeNull();
    expect(transportActionFor(key("]", { metaKey: true }), document.body)).toBeNull();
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
      expect(transportActionFor(key(" "), target)).toBeNull();
    }
  });

  it("treats a button as a valid target", () => {
    const button = document.createElement("button");
    expect(transportActionFor(key(" "), button)).toBe("toggle");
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
