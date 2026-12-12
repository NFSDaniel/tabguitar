# TabStudio user guide

This guide covers installing TabStudio, importing a song, using the player, and fixing common
problems. For the technical background see [How it works](03-how-it-works-en.md) and the
[deep dive](04-deep-dive-en.md).

TabStudio creates a **draft** guitar TAB from an audio file. Treat the result as a starting point
and check it against the recording.

## 1. Install

1. Download `TabStudio-Setup-x.y.z.exe` from the GitHub Releases page.
2. Run the installer. It installs for your user only and does not ask for administrator rights.
3. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**. The
   installer is not code-signed yet.
4. Start TabStudio from the Start menu or the desktop icon.

Requirements: Windows 10/11 x64, 8 GB RAM, about 3 GB of free disk space.

## 2. Import a song

Click **Import** in the navigation bar at the bottom of the window.

| Option | What it does |
|---|---|
| Audio file | An mp3, wav, flac or ogg file, up to 10 minutes long. |
| Title | The song title. Defaults to the file name. |
| Artist | The artist. If the file name looks like `Artist - Title`, the artist is filled in from it. |
| Tuning | **Standard** (E A D G B E), **Eb** (every string half a step lower) or **Drop D** (low string tuned to D). |
| Guitar source | Which stems are transcribed for the guitar notes: `guitar`, or `guitar+other`, which also uses the separated "other" stem. If the guitar part is missing from the TAB, try the other option. |

Once you click start, the progress bar shows the current stage (for example "Separating") and
overall progress. The first import of a song is the slowest step. On a typical PC it takes
roughly 3 to 20 minutes for a 4-minute song; this is a planned estimate and is not yet measured on
a clean PC.

**Cancel.** Click cancel to stop an import. The AI process is stopped and the import is not
completed. Partial results stay in the cache, so the next import of the same file continues
faster.

**One import at a time.** While an import runs, you cannot start a second one. Wait for it to
finish or cancel it.

**Re-importing.** Importing the same file again reuses the cached results. If you only change the
tuning, only the fast final step runs again.

When the import finishes, the song opens in the player.

## 3. My songs

Click **My songs** in the navigation bar.

- **Search:** type part of a title or artist to filter the list. Search ignores case.
- **Open:** click a song to open it in the player. TabStudio remembers the last position and
  speed for each song.
- **Delete:** removes the song's folder and its library entry. Deleting cannot be undone.

## 4. Player

| Control | What it does |
|---|---|
| **Space** | Play or pause. |
| **[** and **]** | Next slower / next faster playback speed (also work on layouts where these keys type other letters, e.g. Romanian). |
| Seek bar and time | Jump to any point in the song. |
| **Click a note** on the TAB | Move the cursor and the playback to that note. |
| **0.5x / 0.75x / 1x** | Change speed without changing the pitch. |
| Mixer, **Mute** | Silence one track. |
| Mixer, **Solo** | Hear only the soloed tracks. |
| Mixer, volume | Adjust one track's level. |

**Tracks.** The mixer has six tracks: guitar, vocals, bass, drums, rest (piano and other
instruments) and click (a metronome built from the detected beats).

**Solo rule.** If at least one track is soloed, only the soloed tracks are heard. Otherwise, muted
tracks are silent and the other tracks play at their volume settings.

**Click track.** The click track starts muted. Unmute it to hear the beat.

**Auto-scroll.** The TAB follows the cursor. If you scroll manually, auto-scroll pauses for three
seconds.

**Loop.** The loop button is present but disabled in this version.

The panel on the right can be collapsed to give the TAB more space.

## 5. Settings

Click **Settings** in the navigation bar.

- **Latency offset (-150 to +150 ms).** Shifts the cursor relative to the sound, to compensate for
  audio delay, for example with Bluetooth headphones. Use the calibration click (a metronome) to
  line up the sound and the cursor by ear, then adjust the slider. A positive value moves the cursor ahead (later in the song); a negative value holds it back.
- **Default tuning.** The tuning preselected when you import a song (Standard until you change it). The guitar source is preselected as "Guitar track only".

Settings are saved in `settings.json` (see section 8).

## 6. Export to Guitar Pro (.gp)

Click **Export .gp** in the top bar, choose where to save the file, and open it in TuxGuitar or
MuseScore. Use the editor to correct wrong notes, rhythms or fingering.

## 7. Help and diagnostics

Click **Help** in the navigation bar. If you report a bug, click **Copy diagnostics**. It copies a
text with the app version, your operating system and the last 50 lines of the application log.
Paste it into your report.

## 8. Where your data lives

All data is stored in `%LOCALAPPDATA%\TabStudio`, which is usually
`C:\Users\<you>\AppData\Local\TabStudio`:

| Path | Content |
|---|---|
| `library.db` | Index of your songs. It can be rebuilt from the song folders. |
| `settings.json` | Your settings. |
| `logs\app.log` | Application log. |
| `logs\worker-<song_id>.log` | Log of the AI process for one song. |
| `cache\` | Runtime caches of the numba and PyTorch libraries. |
| `library\<song_id>\` | One folder per song: the audio, the separated stems, the analysis and `song.json`. |

The AI models are installed next to the program, in the `models` folder of the install location.

**Uninstalling.** The uninstaller removes the program. It asks whether to also delete your song
library and settings. The default answer is **No**, which keeps them.

## 9. Troubleshooting

If an import fails, the error includes a code. Find the code below.

| Code | Meaning | What to do |
|---|---|---|
| `input_not_found` | The file no longer exists at the path you selected. | Choose the file again. |
| `unsupported_format` | The file cannot be read as an audio file. | Convert it to mp3, wav, flac or ogg and import again. |
| `too_long` | The file is longer than 10 minutes. | Cut the song to 10 minutes or less. |
| `decode_failed` | The audio could not be decoded, for example because the file is damaged. | Try the file from its original source. If it still fails, use **Copy diagnostics** and include the worker log path shown in the error. |
| `model_missing` | An AI model file is missing from the `models` folder. | Reinstall TabStudio. |
| `out_of_memory` | The computer ran out of memory during processing. | Close other programs and try again. TabStudio needs at least 8 GB of RAM. |
| `internal` | An unexpected error. | Use **Copy diagnostics** in Help and include it in your report. |

Other problems:

- **The app says an import is already running.** Only one import can run at a time. Wait for the
  current import to finish or cancel it.
- **The sound and the cursor are out of step.** Adjust the latency offset in **Settings** (section 5).
