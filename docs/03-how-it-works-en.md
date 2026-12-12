# How TabStudio works

This is a friendly tour for anyone curious about what happens between "I load an mp3" and "the
guitar TAB scrolls past while the song plays". No music theory or programming is needed. For the
engineering details, see the [deep dive](04-deep-dive-en.md).

## The big idea

A song is a mix of many instruments: vocals, drums, bass, guitar and keyboards, all at once. To
produce a guitar TAB, TabStudio does three things:

1. It **separates** the mix into separate tracks, so the guitar can be heard on its own.
2. It **listens** to the guitar track and writes down which notes are played and when.
3. It **plays the song back** and moves a cursor along the TAB, so you can follow along.

Everything runs on your own computer. No audio is sent anywhere.

## The pipeline, stage by stage

Importing a song runs five stages in order:

| Stage | What it does in plain words |
|---|---|
| **Decode** | Opens your mp3 or wav and stores a clean, uncompressed copy. |
| **Separate** | An AI model splits the song into separate tracks: guitar, vocals, bass, drums and the rest (keyboards and other instruments). |
| **Transcribe** | A second AI model listens to the guitar track and writes down notes: which note, when it starts and how long it lasts. |
| **Beats** | A third AI model finds the beat and the bars, so the notes line up with the music's rhythm. |
| **Build song** | Clean-up, rhythm grid, and fingering. The result is one song file that the player understands. |

Separation takes most of the time. Most of the import progress is spent in that stage.

### Why separate the tracks?

Transcribing a full mix is much harder. Drums, vocals and bass all sound at the same time and
confuse the listener. A separated guitar track is easier to transcribe. The separated tracks are
also what you hear in the mixer, so you can mute the drums to practise over them or solo the guitar
to hear what it plays.

## From notes to frets

A note is a pitch, but a guitar can play the same pitch in several places. The same E can be played
open on the thin high string, or at the 5th fret of the B string, or in other spots.

TabStudio chooses a fingering with a simple rule: it prefers positions that are close together, so
your hand does not have to jump across the neck. It also favours common shapes such as power
chords, which rock guitarists play a lot. The result is one fret and one string for each note.

Fingerings are a guess. Some notes have more than one reasonable position, so the TAB may differ
from the one a guitarist would choose. This is one of the things you correct in the exported file.

## Keeping the cursor in sync

The player does not simply start a timer when you press Play. Instead:

- The audio engine reports how far into the song the sound you are hearing is.
- The beat map (from the Beats stage) converts that time into a position in the score.
- The cursor is placed at that position on the TAB.

Because the cursor follows the sound you hear, not a timer, it stays on the right note even if the
computer is busy. A small **latency offset** in Settings handles the delay of your audio device, so
you can line the cursor up by ear.

## Why speed changes keep the pitch

If you slow a recording down by simply playing it more slowly, the pitch drops too. Slow practice is
much easier with the original pitch.

TabStudio uses a **time stretcher**: a tool that changes the speed of the audio and keeps the pitch
the same. The player supports 0.5x, 0.75x and 1x. At 1x, the stretcher is skipped, so the audio is
passed through unchanged.

Two things matter for practice: the cursor must still line up with the sound at slow speeds, and the
sound must not be distorted. TabStudio checks both by measurement, not by guessing.

## Why it works offline

The AI models are downloaded once, when the program is built, and are checked against known
fingerprints (SHA-256 checksums). They are then stored next to the program. When you use TabStudio,
it loads the models from your disk and never contacts the internet. This also means your recordings
never leave your computer.

## Caching: why the second import is fast

Separation and transcription are slow, so TabStudio saves each stage's output. If you import the same
file again, the saved results are reused. If you only change the tuning, only the quick final stage
runs again.

## Limits to keep in mind

- The TAB is a **draft**. The AI can miss notes, misjudge rhythm or pick an unusual fingering.
- Results were measured on synthetic audio so far. Real recordings are still being tested.
- The AI runs on the processor (CPU). A 4-minute song takes several minutes; longer songs are
  rejected (more than 10 minutes).

Export to Guitar Pro (`.gp`) to correct the draft in TuxGuitar or MuseScore.
