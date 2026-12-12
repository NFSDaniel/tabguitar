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

export interface LibraryModalProps {
  client: ApiClient;
  /** Opens the song. The caller closes this dialog. */
  onOpen: (songId: string) => void;
  /** Called after a song was deleted, so the caller can drop it if it was open. */
  onDeleted: (songId: string) => void;
  onClose: () => void;
}

/** The message for a failed delete: 409 means the song is in use (busy or a locked file). */
function deleteErrorKey(error: unknown): MessageKey {
  if (error instanceof ApiError && (error.status === 409 || error.code === "busy")) {
    return "library.error.busy";
  }
  return "library.error.delete";
}

/** "My songs": filter, open and delete the songs of the library. */
export function LibraryModal({ client, onOpen, onDeleted, onClose }: LibraryModalProps) {
  const [load, setLoad] = useState<LoadState>({ kind: "loading" });
  const [query, setQuery] = useState("");
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<MessageKey | null>(null);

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
                  disabled={deletingId !== null}
                  onClick={() => {
                    onOpen(song.id);
                  }}
                >
                  {t("library.open")}
                </button>
                <button
                  type="button"
                  aria-label={t("library.deleteAria", { title: song.title })}
                  disabled={deletingId !== null}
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

  return (
    <Modal title={t("library.title")} onClose={onClose} escapeCloses={deletingId === null}>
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
      </div>
    </Modal>
  );
}
