import { useEffect, useState } from "react";
import { BottomNav } from "./components/BottomNav";
import { MixerPanel } from "./components/MixerPanel";
import { TabArea } from "./components/TabArea";
import { TopBar } from "./components/TopBar";
import { t } from "./i18n/t";
import { nextSpeed, transportActionFor } from "./lib/transportKeys";
import { songIdFromUrl, usePlayer } from "./player/usePlayer";

/**
 * Application shell (plan §4.8): top bar, centre TAB, right mixer, bottom pill.
 * The open song comes from the `song` query parameter until the library exists.
 */
export function App() {
  const [songId] = useState<string | null>(() => songIdFromUrl(window.location.href));
  const player = usePlayer(songId);
  const { toggle, speed, setSpeed } = player;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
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
  }, [toggle, speed, setSpeed]);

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
      <div className="main">
        <TabArea songId={songId} playback={player.playback} onSeek={player.seek} />
        <MixerPanel tracks={player.mixer} onAction={player.dispatchMixer} />
      </div>
      <BottomNav />
    </div>
  );
}
