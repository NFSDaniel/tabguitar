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

## Security headers on uvicorn-generated responses (Step 52)

### Decision

A custom uvicorn HTTP protocol class (`_HeaderAddingProtocol` in `server.py`) wraps the low-level `send`
method to inject the four cross-origin isolation headers (`Cross-Origin-Opener-Policy`,
`Cross-Origin-Embedder-Policy`, `Cross-Origin-Resource-Policy`, `X-Content-Type-Options`) into *every*
HTTP response, including error responses that uvicorn generates **before** the ASGI middleware runs
(e.g. 400 for a malformed request line, 400 for an invalid `Host` header in HTTP/1.1, 501 for an unknown
method).

The Starlette middleware (`_SecurityMiddleware`) continues to add the same headers for normal application
responses; the protocol wrapper ensures they are present even on early error responses.

### Rationale

- **Simplicity**: A protocol subclass is a single, focused class (~30 lines) that hooks into uvicorn's
  standard extension point (`http_protocol_class` in `uvicorn.Config`). No changes to the ASGI app or
  middleware stack are needed.
- **Completeness**: It catches *all* HTTP responses at the socket level, including those uvicorn emits
  during request parsing before the application is invoked.
- **No new dependencies**: Uses only uvicorn's public configuration API.
- **Performance**: The header tuples are pre-encoded once at module load; the wrapper only checks for
  existing headers and appends if absent — negligible overhead.

### Alternatives considered

1. **ASGI middleware only** — does not see uvicorn's own error responses (rejected).
2. **Response filter / wrapper app** — same limitation as middleware; uvicorn errors bypass the ASGI app.
3. **Custom uvicorn `Server` subclass** — more invasive; protocol class is the intended extension point.
4. **Patch `uvicorn.protocols.http.httptools_impl.HttpProtocol.send` at runtime** — fragile and hard to test.
