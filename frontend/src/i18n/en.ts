// All visible interface strings. The interface language is English in the MVP (plan §2).
// Placeholders such as {value} are filled by t() in ./t.ts.
export const en = {
  "app.name": "TabStudio",

  "transport.play": "Play",
  "transport.pause": "Pause",
  "transport.seek": "Playback position",
  "transport.time": "{current} / {total}",
  "transport.speedGroup": "Playback speed",
  "transport.speed": "{value}x",
  "transport.speedAria": "Speed {value}x",
  "transport.loop": "Loop",
  "transport.loopUnavailable": "Loop is not available yet",

  "tab.label": "Guitar tab",
  "tab.placeholder": "The tab will appear here once a song is open.",
  "tab.loading": "Loading the tab…",
  "tab.loadFailed": "The tab could not be loaded.",
  "tab.beatMismatch": "The tab shows {actual} beats, but the song has {expected} events. The beats and the song do not match, so the cursor would be out of step with the music.",
  "tab.retry": "Try again",

  "mixer.title": "Mixer",
  "mixer.expand": "Expand mixer",
  "mixer.collapse": "Collapse mixer",
  "mixer.mute": "M",
  "mixer.muteAria": "Mute {track}",
  "mixer.solo": "S",
  "mixer.soloAria": "Solo {track}",
  "mixer.volumeAria": "Volume of {track}",
  "mixer.track.guitar": "Guitar",
  "mixer.track.vocals": "Vocals",
  "mixer.track.bass": "Bass",
  "mixer.track.drums": "Drums",
  "mixer.track.rest": "Rest (piano and other)",
  "mixer.track.click": "Click",

  "nav.label": "Main navigation",
  "nav.songs": "My songs",
  "nav.import": "Import",
  "nav.settings": "Settings",
  "nav.help": "Help",
} as const;
