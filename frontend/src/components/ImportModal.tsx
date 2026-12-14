import { type SyntheticEvent, useEffect, useMemo, useRef, useState } from "react";
import { type ApiClient, type GuitarSource, type ImportRequest, type TuningId } from "../api/client";
import { importErrorKey } from "../import/importErrors";
import { type EventStreamFactory, useImport } from "../import/useImport";
import { type ImportState, type ImportStage } from "../import/importReducer";
import { suggestTitleAndArtist } from "../import/fileName";
import { type MessageKey, t } from "../i18n/t";
import { TUNINGS, tuningLabelKey, tuningOrDefault } from "../settings/tuning";
import { Modal } from "./Modal";

const STAGE_LABEL: Record<ImportStage, MessageKey> = {
  decode: "import.stage.decode",
  separate: "import.stage.separate",
  transcribe_raw: "import.stage.transcribe_raw",
  beats: "import.stage.beats",
  build_song: "import.stage.build_song",
};

const SOURCE_LABEL: Record<GuitarSource, MessageKey> = {
  auto: "import.source.auto",
  guitar: "import.source.guitar",
  "guitar+other": "import.source.guitarOther",
  melodic: "import.source.melodic",
  mix: "import.source.mix",
};

function guitarSourceOrDefault(value: string): GuitarSource {
  if (value === "auto" || value === "guitar" || value === "guitar+other" || value === "melodic" || value === "mix") {
    return value;
  }
  return "auto";
}

export interface ImportModalProps {
  client: ApiClient;
  /** Path of the audio file the native dialog returned. */
  filePath: string;
  /** Called once the song is ready. The caller opens it and closes this dialog. */
  onDone: (songId: string) => void;
  onClose: () => void;
  /** Progress stream factory; defaults to EventSource. */
  createStream?: EventStreamFactory;
}

/** Import dialog: options first, then the progress of the job until it ends. */
export function ImportModal({ client, filePath, onDone, onClose, createStream }: ImportModalProps) {
  const { state, start, cancel } = useImport({ client, createStream });
  const suggestion = useMemo(() => suggestTitleAndArtist(filePath), [filePath]);
  const [title, setTitle] = useState(suggestion.title);
  const [artist, setArtist] = useState(suggestion.artist);
  const [tuning, setTuning] = useState<TuningId>("standard");
  const [guitarSource, setGuitarSource] = useState<GuitarSource>("auto");

  // The saved default tuning preselects the select; standard stays when the settings cannot be read.
  useEffect(() => {
    let active = true;
    void client
      .getSettings()
      .then((settings) => {
        if (active) {
          setTuning(tuningOrDefault(settings.default_tuning));
        }
      })
      .catch(() => {
        // Keep the standard tuning.
      });
    return () => {
      active = false;
    };
  }, [client]);

  const { status, songId } = state;
  useEffect(() => {
    if (status === "done" && songId !== null) {
      onDone(songId);
    }
  }, [status, songId, onDone]);

  const submit = (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    const request: ImportRequest = { path: filePath, tuning, guitar_source: guitarSource };
    const cleanTitle = title.trim();
    const cleanArtist = artist.trim();
    if (cleanTitle !== "") {
      request.title = cleanTitle;
    }
    if (cleanArtist !== "") {
      request.artist = cleanArtist;
    }
    start(request);
  };

  const idle = status === "idle";

  return (
    <Modal
      title={idle ? t("import.title") : t("import.progressTitle")}
      onClose={onClose}
      escapeCloses={idle || status === "error" || status === "cancelled"}
    >
      {idle ? (
        <form className="modal-form" onSubmit={submit}>
          <p className="modal-file">{filePath}</p>
          <label className="field">
            <span>{t("import.field.title")}</span>
            <input type="text" value={title} onChange={(event) => { setTitle(event.currentTarget.value); }} />
          </label>
          <label className="field">
            <span>{t("import.field.artist")}</span>
            <input type="text" value={artist} onChange={(event) => { setArtist(event.currentTarget.value); }} />
          </label>
          <label className="field">
            <span>{t("import.field.tuning")}</span>
            <select
              value={tuning}
              onChange={(event) => {
                setTuning(tuningOrDefault(event.currentTarget.value));
              }}
            >
              {TUNINGS.map((value) => (
                <option key={value} value={value}>
                  {t(tuningLabelKey(value))}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>{t("import.field.guitarSource")}</span>
            <select
              value={guitarSource}
              onChange={(event) => {
                setGuitarSource(guitarSourceOrDefault(event.currentTarget.value));
              }}
            >
              {(Object.keys(SOURCE_LABEL) as GuitarSource[]).map((value) => (
                <option key={value} value={value}>
                  {t(SOURCE_LABEL[value])}
                </option>
              ))}
            </select>
          </label>
          <div className="modal-actions">
            <button type="button" onClick={onClose}>
              {t("common.cancel")}
            </button>
            <button type="submit" className="modal-primary">
              {t("import.start")}
            </button>
          </div>
        </form>
      ) : (
        <ImportProgress state={state} onCancel={cancel} onClose={onClose} />
      )}
    </Modal>
  );
}

interface ImportProgressProps {
  state: ImportState;
  onCancel: () => void;
  onClose: () => void;
}

/** Stage, overall progress and the Cancel / Close buttons of a running or finished import. */
export function ImportProgress({ state, onCancel, onClose }: ImportProgressProps) {
  const primaryRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    primaryRef.current?.focus();
  }, []);

  const percent = Math.round(state.overall * 100);
  const stageText = state.stage === null ? t("import.starting") : t(STAGE_LABEL[state.stage]);

  if (state.status === "error") {
    return (
      <div className="modal-body">
        <p className="modal-alert" role="alert">
          {t(importErrorKey(state.errorCode))}
        </p>
        <div className="modal-actions">
          <button type="button" ref={primaryRef} onClick={onClose}>
            {t("common.close")}
          </button>
        </div>
      </div>
    );
  }

  if (state.status === "cancelled") {
    return (
      <div className="modal-body">
        <p role="status">{t("import.cancelled")}</p>
        <div className="modal-actions">
          <button type="button" ref={primaryRef} onClick={onClose}>
            {t("common.close")}
          </button>
        </div>
      </div>
    );
  }

  if (state.status === "done") {
    return <p role="status">{t("import.done")}</p>;
  }

  return (
    <div className="modal-body">
      <p role="status">{stageText}</p>
      <div
        className="progress"
        role="progressbar"
        aria-label={t("import.progressTitle")}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={t("import.overall", { percent })}
      >
        <div className="progress-fill" style={{ width: `${String(percent)}%` }} />
      </div>
      <p className="modal-meta">{t("import.overall", { percent })}</p>
      <div className="modal-actions">
        <button type="button" ref={primaryRef} onClick={onCancel} disabled={state.status === "starting" || state.cancelling}>
          {state.cancelling ? t("import.cancelling") : t("import.cancel")}
        </button>
      </div>
    </div>
  );
}
