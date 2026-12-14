import { useEffect, useState } from "react";
import { ApiError, type ApiClient, type SongSummary } from "../api/client";
import { filterSongs, formatSongDate } from "../library/libraryFilter";
import { type MessageKey, t } from "../i18n/t";
import { formatTime } from "../lib/time";
import { Modal } from "./Modal";

type LoadState =
  | { readonly kind: "loading" }
  | { readonly kind: "ready"; readonly songs: readonly SongSummary[] }
  | { readonly kind: "error" };

type ReprocessOptions = {
  tuning: "standard" | "eb" | "dropd";
  guitar_source: "auto" | "guitar" | "guitar+other" | "melodic" | "mix";
};

type ReprocessModalState =
  | { readonly kind: "closed" }
  | { readonly kind: "open"; readonly song: SongSummary; readonly options: ReprocessOptions };

export interface LibraryModalProps {
  client: ApiClient;
  /** Opens the song. The caller closes this dialog. */
  onOpen: (songId: string) => void;
  /** Called after a song was deleted, so the caller can drop it if it was open. */
  onDeleted: (songId: string) => void;
  /** Called when a reprocess job starts, with the job ID. The caller shows the progress modal. */
  onReprocessStart: (jobId: string) => void;
  onClose: () => void;
}

/** The message for a failed delete: 409 means the song is in use (busy or a locked file). */
function deleteErrorKey(error: unknown): MessageKey {
  if (error instanceof ApiError && (error.status === 409 || error.code === "busy")) {
    return "library.error.busy";
  }
  return "library.error.delete";
}

function reprocessErrorKey(error: unknown): MessageKey {
  if (error instanceof ApiError) {
    if (error.status === 409 || error.code === "busy") {
      return "import.error.busy";
    }
    if (error.status === 404) {
      return "library.error.delete"; // song not found
    }
    if (error.status === 400) {
      return "import.error.generic";
    }
  }
  return "import.error.generic";
}

function defaultReprocessOptions(song: SongSummary): ReprocessOptions {
  return {
    tuning: song.tuning as ReprocessOptions["tuning"],
    guitar_source: "auto",
  };
}

function guitarSourceOptions(): readonly { value: ReprocessOptions["guitar_source"]; label: string }[] {
  return [
    { value: "auto", label: t("import.source.auto") },
    { value: "guitar", label: t("import.source.guitar") },
    { value: "guitar+other", label: t("import.source.guitarOther") },
    { value: "melodic", label: t("import.source.melodic") },
    { value: "mix", label: t("import.source.mix") },
  ];
}

function tuningOptions(): readonly { value: ReprocessOptions["tuning"]; label: string }[] {
  return [
    { value: "standard", label: t("tuning.standard") },
    { value: "eb", label: t("tuning.eb") },
    { value: "dropd", label: t("tuning.dropd") },
  ];
}

/** "My songs": filter, open, delete and reprocess the songs of the library. */
export function LibraryModal({ client, onOpen, onDeleted, onReprocessStart, onClose }: LibraryModalProps) {
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });
  const [query, setQuery] = useState("");
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<MessageKey | null>(null);
  const [reprocessState, setReprocessState] = useState<ReprocessModalState>({ kind: "closed" });
  const [reprocessError, setReprocessError] = useState<MessageKey | null>(null);
  const [reprocessing, setReprocessing] = useState(false);

  useEffect(() => {
    let active = true;
    client.listSongs().then(
      (songs) => {
        if (active) {
          setLoad({ kind: "ready", songs });
        }
      },
      () => {
        if (active) {
          setLoad({ kind: "error" });
        }
      },
    );
    return () => {
      active = false;
    };
  }, [client]);

  const remove = (song: SongSummary) => {
    setDeletingId(song.id);
    setDeleteError(null);
    client.deleteSong(song.id).then(
      () => {
        setDeletingId(null);
        setConfirmId(null);
        setLoad((previous) =>
          previous.kind === "ready"
            ? { kind: "ready", songs: previous.songs.filter((item) => item.id !== song.id) }
            : previous,
        );
        onDeleted(song.id);
      },
      (error: unknown) => {
        setDeletingId(null);
        setConfirmId(null);
        setDeleteError(deleteErrorKey(error));
      },
    );
  };

  const openReprocessModal = (song: SongSummary) => {
    setReprocessState({ kind: "open", song, options: defaultReprocessOptions(song) });
    setReprocessError(null);
  };

  const closeReprocessModal = () => {
    setReprocessState({ kind: "closed" });
  };

  const updateReprocessOption = <K extends keyof ReprocessOptions>(
    key: K,
    value: ReprocessOptions[K]
  ) => {
    if (reprocessState.kind === "open") {
      setReprocessState({ ...reprocessState, options: { ...reprocessState.options, [key]: value } });
    }
  };

  const startReprocess = () => {
    if (reprocessState.kind !== "open" || reprocessing) return;
    setReprocessing(true);
    setReprocessError(null);
    const { song, options } = reprocessState;
    client.reprocessSong(song.id, options).then(
      (result) => {
        setReprocessing(false);
        closeReprocessModal();
        onReprocessStart(result.job_id);
      },
      (error: unknown) => {
        setReprocessing(false);
        setReprocessError(reprocessErrorKey(error));
      },
    );
  };

  const renderList = (songs: readonly SongSummary[]) => {
    if (songs.length === 0) {
      return <p className="modal-meta">{t("library.empty")}</p>;
    }
    const visible = filterSongs(songs, query);
    if (visible.length === 0) {
      return <p className="modal-meta">{t("library.noMatches")}</p>;
    }
    return (
      <ol className="library-list">
        {visible.map((song) => (
          <li key={song.id} className="library-item">
            <div className="library-info">
              <span className="library-title">{song.title}</span>
              <span className="library-meta">
                {song.artist !== "" && <span>{song.artist}</span>}
                <span>{formatTime(song.duration_sec)}</span>
                <span>{formatSongDate(song.created_at)}</span>
              </span>
            </div>
            {confirmId === song.id ? (
              <div className="library-confirm" role="group" aria-label={t("library.confirmLabel", { title: song.title })}>
                <p>{t("library.confirmDelete", { title: song.title })}</p>
                <div className="modal-actions">
                  <button
                    type="button"
                    onClick={() => {
                      setConfirmId(null);
                    }}
                    disabled={deletingId !== null}
                  >
                    {t("common.cancel")}
                  </button>
                  <button
                    type="button"
                    className="modal-danger"
                    onClick={() => {
                      remove(song);
                    }}
                    disabled={deletingId !== null}
                  >
                    {t("library.confirmYes")}
                  </button>
                </div>
              </div>
            ) : (
              <div className="library-actions">
                <button
                  type="button"
                  aria-label={t("library.openAria", { title: song.title })}
                  disabled={deletingId !== null || reprocessing}
                  onClick={() => {
                    onOpen(song.id);
                  }}
                >
                  {t("library.open")}
                </button>
                <button
                  type="button"
                  aria-label={t("library.reprocessAria", { title: song.title })}
                  disabled={deletingId !== null || reprocessing}
                  onClick={() => {
                    openReprocessModal(song);
                  }}
                >
                  {t("library.reprocess")}
                </button>
                <button
                  type="button"
                  aria-label={t("library.deleteAria", { title: song.title })}
                  disabled={deletingId !== null || reprocessing}
                  onClick={() => {
                    setConfirmId(song.id);
                  }}
                >
                  {t("library.delete")}
                </button>
              </div>
            )}
          </li>
        ))}
      </ol>
    );
  };

  const renderReprocessModal = () => {
    if (reprocessState.kind !== "open") return null;
    const { song, options } = reprocessState;
    return (
      <Modal title={t("reprocess.title")} onClose={closeReprocessModal} escapeCloses={!reprocessing}>
        <div className="modal-body">
          <p className="modal-meta">{song.title}</p>
          {reprocessError !== null && (
            <p className="modal-alert" role="alert">
              {t(reprocessError)}
            </p>
          )}
          <div className="reprocess-fields">
            <div className="reprocess-field">
              <label htmlFor="reprocess-tuning">{t("reprocess.tuning")}</label>
              <select
                id="reprocess-tuning"
                value={options.tuning}
                onChange={(e) => {
                  updateReprocessOption("tuning", e.target.value as ReprocessOptions["tuning"]);
                }}
                disabled={reprocessing}
              >
                {tuningOptions().map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="reprocess-field">
              <label htmlFor="reprocess-guitar-source">{t("reprocess.guitarSource")}</label>
              <select
                id="reprocess-guitar-source"
                value={options.guitar_source}
                onChange={(e) => {
                  updateReprocessOption("guitar_source", e.target.value as ReprocessOptions["guitar_source"]);
                }}
                disabled={reprocessing}
              >
                {guitarSourceOptions().map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="modal-actions">
            <button
              type="button"
              onClick={closeReprocessModal}
              disabled={reprocessing}
            >
              {t("common.cancel")}
            </button>
            <button
              type="button"
              className="modal-primary"
              onClick={startReprocess}
              disabled={reprocessing}
            >
              {reprocessing ? t("reprocess.confirming") : t("reprocess.confirm")}
            </button>
          </div>
        </div>
      </Modal>
    );
  };

  return (
    <Modal title={t("library.title")} onClose={onClose} escapeCloses={deletingId === null && reprocessState.kind === "closed"}>
      <div className="modal-body">
        {load.kind === "ready" && (
          <input
            type="search"
            className="library-filter"
            aria-label={t("library.filterLabel")}
            placeholder={t("library.filterPlaceholder")}
            value={query}
            onChange={(event) => {
              setQuery(event.currentTarget.value);
            }}
          />
        )}
        {deleteError !== null && (
          <p className="modal-alert" role="alert">
            {t(deleteError)}
          </p>
        )}
        {load.kind === "loading" && <p role="status">{t("library.loading")}</p>}
        {load.kind === "error" && (
          <p className="modal-alert" role="alert">
            {t("library.loadFailed")}
          </p>
        )}
        {load.kind === "ready" && renderList(load.songs)}
        {renderReprocessModal()}
      </div>
    </Modal>
  );
}
