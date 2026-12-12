import { useState } from "react";
import { BottomNav } from "./components/BottomNav";
import { MixerPanel } from "./components/MixerPanel";
import { TabArea } from "./components/TabArea";
import { TopBar } from "./components/TopBar";

/**
 * Application shell (plan §4.8): top bar, centre TAB, right mixer, bottom pill.
 * Transport state is a local placeholder until the audio engine exists (Steps 28 and 30).
 */
export function App() {
  const [playing, setPlaying] = useState(false);
  const [position, setPosition] = useState(0);
  const [speed, setSpeed] = useState(1);
  const duration = 0;

  return (
    <div className="app">
      <TopBar
        playing={playing}
        position={position}
        duration={duration}
        speed={speed}
        onTogglePlay={() => {
          setPlaying((value) => !value);
        }}
        onSeek={setPosition}
        onSpeedChange={setSpeed}
      />
      <div className="main">
        <TabArea />
        <MixerPanel />
      </div>
      <BottomNav />
    </div>
  );
}
