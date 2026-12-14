import type { model } from "@coderline/alphatab";
import { useCallback, useEffect, useState } from "react";
import { type ApiClient, getApiClient } from "./api/client";
import { BottomNav, type NavItem } from "./components/BottomNav";
import { HelpModal } from "./components/HelpModal";
import { ImportModal } from "./components/ImportModal";
import { JobProgressModal } from "./components/JobProgressModal";
import { LibraryModal } from "./components/LibraryModal";
import { MixerPanel } from "./components/MixerPanel";
import { SettingsModal } from "./components/SettingsModal";
import { TabArea } from "./components/TabArea";
import { TopBar } from "./components/TopBar";
import { exportFileName } from "./export/exportName";
import { type MessageKey, t } from "./i18n/t";
import { nextSpeed, transportActionFor } from "./lib/transportKeys";
import { songIdFromUrl, usePlayer } from "./player/usePlayer";
import { exportScoreBytes } from "./tab/exportGp";

export interface AppProps {
  /** API client; defaults to the app-wide client set up at startup. */
  client?: ApiClient;
}

/** Which modal is open. "none" when the window shows only the TAB. */
type OpenModal = "none" | NavItem;

/** The score of one song, tagged with the song so a score of an earlier song is never exported. */
interface ScoreState {
  readonly songId: string;
  readonly score: model.Score;
}

/** Set or remove the `song` parameter of the page address. The other parameters (the token) stay. */
function writeSongParam(songId: string | null): void {
  const url = new URL(window.location.href);
  if (songId === null) {
    url.searchParams.delete("song");
  } else {
    url.searchParams.set("song", songId);
  }
  window.history.replaceState(window.history.state, "", url.href);
}

/**
 * Application shell (plan §4.8): top bar, centre TAB, right mixer, bottom pill and the modals
 * (import, My songs, settings, help). The open song is kept in state and in the `song` parameter.
 */
export function App({ client: clientOption }: AppProps = {}) {
  const client = clientOption ?? getApiClient();
  const [songId, setSongId] = useState<string | null>(() => songIdFromUrl(window.location.href));
  const [openModal, setOpenModal] = useState<OpenModal>("none");
  const [importPath, setImportPath] = useState<string | null>(null);
  const [reprocessJobId, setReprocessJobId] = useState<string | null>(null);
  const [picking, setPicking] = useState(false);
  const [scoreState, setScoreState] = useState<ScoreState | null>(null);
  const [exporting, setExporting] = useState(false);
  const [notice, setNotice] = useState<MessageKey | null>(null);
  const player = usePlayer(songId);
  const { toggle, speed, setSpeed } = player;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      // While a dialog is open the keys belong to it (Space presses a focused button, for example).
      if (openModal !== "none") {
        return;
      }
      const action = transportActionFor(event, event.target);
      if (action === null) {
        return;
      }
      event.preventDefault();
      if (action === "toggle") {
        if (!event.repeat) {
          toggle();
        }
      } else {
        setSpeed(nextSpeed(speed, action));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [toggle, speed, setSpeed, openModal]);

  const openSong = useCallback((id: string | null) => {
    setSongId(id);
    setOpenModal("none");
    setNotice(null);
    writeSongParam(id);
  }, []);

  const closeModal = useCallback(() => {
    setOpenModal("none");
  }, []);

  const handleScoreReady = useCallback((id: string, score: model.Score) => {
    setScoreState({ songId: id, score });
  }, []);

  const handleReprocessStart = useCallback((jobId: string) => {
    setReprocessJobId(jobId);
  }, []);

  // Deleting the open song only clears the TAB: the library dialog stays open.
  const handleDeleted = (deletedId: string) => {
    if (deletedId === songId) {
      setSongId(null);
      writeSongParam(null);
    }
  };

  const chooseImport = async () => {
    if (picking) {
      return;
    }
    setPicking(true);
    setNotice(null);
    try {
      const path = await client.openAudioDialog();
      if (path !== null) {
        setImportPath(path);
        setOpenModal("import");
      }
    } catch {
      setNotice("import.dialogFailed");
    } finally {
      setPicking(false);
    }
  };

  const handleNav = (item: NavItem) => {
    if (item === "import") {
      void chooseImport();
      return;
    }
    setNotice(null);
    setOpenModal(item);
  };

  const canExport = scoreState !== null && scoreState.songId === songId;

  const exportSong = async () => {
    if (scoreState === null || scoreState.songId !== songId || exporting) {
      return;
    }
    const { score } = scoreState;
    setExporting(true);
    setNotice(null);
    try {
      const bytes = await exportScoreBytes(score);
      const result = await client.exportFile(exportFileName(score.title), bytes);
      setNotice(result.saved_path === null ? null : "export.saved");
    } catch {
      setNotice("export.failed");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="app">
      <TopBar
        playing={player.playing}
        position={player.position}
        duration={player.duration}
        speed={player.speed}
        ready={player.playback !== null}
        onTogglePlay={player.toggle}
        onSeek={player.seek}
        onSpeedChange={player.setSpeed}
        canExport={canExport}
        exporting={exporting}
        onExport={() => {
          void exportSong();
        }}
      />
      {player.status === "loading" && (
        <p className="player-status" role="status">
          {t("player.loading")}
        </p>
      )}
      {player.error !== null && (
        <p className="player-alert" role="alert">
          {t(player.error)}
        </p>
      )}
      {notice !== null && (
        <p className="player-status" role="status">
          {t(notice)}
        </p>
      )}
      <div className="main">
        <TabArea songId={songId} playback={player.playback} onSeek={player.seek} onScoreReady={handleScoreReady} />
        <MixerPanel tracks={player.mixer} onAction={player.dispatchMixer} />
      </div>
      <BottomNav current={openModal === "none" ? null : openModal} onSelect={handleNav} />

      {openModal === "import" && importPath !== null && (
        <ImportModal
          client={client}
          filePath={importPath}
          onDone={(doneSongId) => {
            openSong(doneSongId);
          }}
          onClose={closeModal}
        />
      )}
      {openModal === "library" && (
        <LibraryModal
          client={client}
          onOpen={openSong}
          onDeleted={handleDeleted}
          onReprocessStart={handleReprocessStart}
          onClose={closeModal}
        />
      )}
      {reprocessJobId !== null && (
        <JobProgressModal
          client={client}
          jobId={reprocessJobId}
          onFinish={() => {
            setReprocessJobId(null);
            // The song is already open from the library, so we just close the progress modal.
          }}
          onClose={() => {
            setReprocessJobId(null);
          }}
        />
      )}
      {openModal === "settings" && (
        <SettingsModal
          client={client}
          onSaved={(saved) => {
            player.setLatencyOffset(saved.latency_offset_ms);
            closeModal();
          }}
          onClose={closeModal}
        />
      )}
      {openModal === "help" && <HelpModal client={client} onClose={closeModal} />}
    </div>
  );
}
