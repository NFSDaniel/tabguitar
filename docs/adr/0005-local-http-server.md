# ADR-0005: Local HTTP server between Python and the UI

- Status: accepted (spike B, step 5; the plan decision of §2 is confirmed)
- Date: 2026-12-11

## Context

Plan §2 chose a Starlette/uvicorn server on `127.0.0.1` (random port, token) over a pywebview JS bridge. The
audio engine is the reason to check it: decoded stems must reach the worklet without passing through a JSON
bridge, and the page should be developable in a plain browser.

## Decision

Keep the HTTP server. Spike B served the page, the fixture (`.flac`, `.json`, `.alphatex`), the alphaTab
font, the worklet module and the Signalsmith WASM worklet from a plain same-origin HTTP server with these
headers on every response, exactly as plan §4.6 specifies:

```
Cross-Origin-Opener-Policy: same-origin
Cross-Origin-Embedder-Policy: require-corp
Cross-Origin-Resource-Policy: same-origin
```

Result: `crossOriginIsolated === true`, `AudioContext({sampleRate: 44100})` honoured, `fetch` +
`decodeAudioData` of FLAC works, the `AudioWorklet` module and the WASM compile inside it work, alphaTab
renders with its font, zero console errors. Isolation also unlocks `SharedArrayBuffer` later if the engine
needs it (not used now).

## Consequences

- Same-origin only: every asset must come from the same server (no CDN fonts), otherwise `require-corp`
  blocks it. Plan already bundles fonts locally.
- Do not add a CSP that forbids `unsafe-eval` / `wasm-unsafe-eval` (ADR-0003).
- `/media` must support `Range` requests only if we later stream audio; the current plan fetches whole files.
- Not covered by the spike (to verify at steps 23-27): the token/`Host` checks, and behaviour inside pywebview's
  WebView2 (the spike ran in a Chromium pane and the user's browser).
