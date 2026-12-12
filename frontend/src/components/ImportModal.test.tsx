import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { en } from "../i18n/en";
import { t } from "../i18n/t";
import { type EventStream, EVENT_STREAM_CLOSED } from "../import/useImport";
import { fakeClient, jsonResponse, urlOf } from "../test/fakeApi";
import { ImportModal } from "./ImportModal";

class FakeStream implements EventStream {
  onmessage: ((event: MessageEvent<string>) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  readyState = 1;
  closed = false;

  close(): void {
    this.closed = true;
    this.readyState = EVENT_STREAM_CLOSED;
  }

  send(message: unknown): void {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(message) }));
  }
}

const FILE = "C:\\Music\\Radiohead - Creep.mp3";

function renderImport(options: { defaultTuning?: string; startResponse?: () => Response } = {}) {
  const streams: FakeStream[] = [];
  const { client, fetchFn } = fakeClient({
    "GET /api/settings": () =>
      jsonResponse({ latency_offset_ms: 0, default_tuning: options.defaultTuning ?? "standard" }),
    "POST /api/import": options.startResponse ?? (() => jsonResponse({ job_id: "job-1" }, 202)),
    "POST /api/jobs/job-1/cancel": () => new Response(null, { status: 204 }),
  });
  const onDone = vi.fn();
  const onClose = vi.fn();
  render(
    <ImportModal
      client={client}
      filePath={FILE}
      onDone={onDone}
      onClose={onClose}
      createStream={() => {
        const stream = new FakeStream();
        streams.push(stream);
        return stream;
      }}
    />,
  );
  return { fetchFn, onDone, onClose, streams };
}

function submitWithDefaults() {
  fireEvent.click(screen.getByRole("button", { name: en["import.start"] }));
}

describe("ImportModal options", () => {
  it("prefills title and artist from the file name", () => {
    renderImport();

    expect(screen.getByLabelText<HTMLInputElement>(en["import.field.title"]).value).toBe("Creep");
    expect(screen.getByLabelText<HTMLInputElement>(en["import.field.artist"]).value).toBe("Radiohead");
  });

  it("preselects the saved default tuning", async () => {
    renderImport({ defaultTuning: "eb" });

    await waitFor(() => {
      expect(screen.getByLabelText<HTMLSelectElement>(en["import.field.tuning"]).value).toBe("eb");
    });
  });

  it("defaults guitar source to auto", async () => {
    const { fetchFn } = renderImport();
    expect(screen.getByLabelText<HTMLSelectElement>(en["import.field.guitarSource"]).value).toBe("auto");

    submitWithDefaults();
    await waitFor(() => {
      expect(fetchFn.mock.calls.some(([input]) => urlOf(input) === "/api/import")).toBe(true);
    });
    const importCall = fetchFn.mock.calls.find(([input]) => urlOf(input) === "/api/import");
    const sent = importCall?.[1]?.body;
    expect(typeof sent === "string" ? (JSON.parse(sent) as unknown) : null).toMatchObject({
      guitar_source: "auto",
    });
  });

  it("allows selecting melodic as the guitar source", async () => {
    const { fetchFn } = renderImport();
    fireEvent.change(screen.getByLabelText(en["import.field.guitarSource"]), { target: { value: "melodic" } });
    submitWithDefaults();

    await waitFor(() => {
      expect(fetchFn.mock.calls.some(([input]) => urlOf(input) === "/api/import")).toBe(true);
    });
    const importCall = fetchFn.mock.calls.find(([input]) => urlOf(input) === "/api/import");
    const sent = importCall?.[1]?.body;
    expect(typeof sent === "string" ? (JSON.parse(sent) as unknown) : null).toMatchObject({
      guitar_source: "melodic",
    });
  });

  it("starts the import with the chosen options and the edited title", async () => {
    const { fetchFn } = renderImport();
    await waitFor(() => {
      expect(fetchFn.mock.calls.some(([input]) => urlOf(input) === "/api/settings")).toBe(true);
    });

    fireEvent.change(screen.getByLabelText(en["import.field.title"]), { target: { value: "  New title " } });
    fireEvent.change(screen.getByLabelText(en["import.field.artist"]), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText(en["import.field.guitarSource"]), { target: { value: "guitar+other" } });
    submitWithDefaults();

    await waitFor(() => {
      expect(fetchFn.mock.calls.some(([input]) => urlOf(input) === "/api/import")).toBe(true);
    });
    const importCall = fetchFn.mock.calls.find(([input]) => urlOf(input) === "/api/import");
    const sent = importCall?.[1]?.body;
    expect(typeof sent === "string" ? (JSON.parse(sent) as unknown) : null).toEqual({
      path: FILE,
      tuning: "standard",
      guitar_source: "guitar+other",
      title: "New title",
    });
  });

  it("closes on Escape while the options are shown", () => {
    const { onClose } = renderImport();

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("ImportModal progress", () => {
  it("shows the stage in plain words and the overall percent, then opens the song when done", async () => {
    const { onDone, streams } = renderImport();
    submitWithDefaults();
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    act(() => {
      streams[0]?.send({ type: "stage", stage: "separate", state: "start" });
      streams[0]?.send({ type: "progress", stage: "separate", fraction: 0.5, overall: 0.4 });
    });

    screen.getByText(en["import.stage.separate"]);
    const bar = screen.getByRole("progressbar");
    expect(bar.getAttribute("aria-valuenow")).toBe("40");
    expect(screen.getByRole("dialog", { name: en["import.progressTitle"] })).toBeDefined();

    act(() => {
      streams[0]?.send({ type: "done", song_id: "song-3" });
    });
    await waitFor(() => {
      expect(onDone).toHaveBeenCalledWith("song-3");
    });
  });

  it("does not close on Escape while the import runs", async () => {
    const { onClose, streams } = renderImport();
    submitWithDefaults();
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });

  it("cancels the job from the progress view", async () => {
    const { fetchFn, streams } = renderImport();
    submitWithDefaults();
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: en["import.cancel"] }).hasAttribute("disabled")).toBe(false);
    });

    fireEvent.click(screen.getByRole("button", { name: en["import.cancel"] }));
    await waitFor(() => {
      expect(fetchFn.mock.calls.some(([input]) => urlOf(input) === "/api/jobs/job-1/cancel")).toBe(true);
    });
  });

  it("shows the message for a busy error with a Close button", async () => {
    const { onClose } = renderImport({ startResponse: () => jsonResponse({ error: "busy", message: "busy" }, 409) });
    submitWithDefaults();

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe(en["import.error.busy"]);

    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: en["common.close"] }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("shows the message of a server error code", async () => {
    const { streams } = renderImport();
    submitWithDefaults();
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    act(() => {
      streams[0]?.send({ type: "error", code: "too_long", message: "x", log: null });
    });
    expect(screen.getByRole("alert").textContent).toBe(t("import.error.too_long"));
  });

  it("says that the import was cancelled", async () => {
    const { streams } = renderImport();
    submitWithDefaults();
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    act(() => {
      streams[0]?.send({ type: "cancelled" });
    });
    screen.getByText(en["import.cancelled"]);
  });
});
