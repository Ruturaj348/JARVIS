# JARVIS — How the Microphone and Voice System Works

Version 0.2. This document describes the voice system as it is implemented in the
source tree, what each part does, and how the four interfaces share it.

---

## 1. The one rule

There is exactly **one** microphone stream and **one** voice session at a time.

```
Normal Mode mic ─┐
Sidebar mic ─────┤
Combat Mode mic ─┼──► POST /api/voice/*  ──►  VoiceSessionController
Research mic ────┘                                  │
                                                    ▼
                                   WASAPI input → 16 kHz mono PCM → Vosk
                                                    │
                                                    ▼
                                     runtime._on_voice_transcript (single consumer)
                                                    │
                        ┌───────────────────────────┼───────────────────────────┐
                        ▼                           ▼                           ▼
                 Normal Mode router          Combat Mode                 Deep Research
                 (typed + voice)             (approval flow)             (query field)
```

The browser never opens the microphone itself. Every mic button is a thin
controller that calls the backend:

- `POST /api/voice/start` — start, or attach to the already running session.
- `POST /api/voice/stop` — finalize audio, transcribe, run the command.
- `POST /api/voice/cancel` — throw the recording away, run nothing.
- `POST /api/voice/status` — the state every UI polls (the backend is authoritative).
- `POST /api/voice/devices` — list real input devices.

`/api/voice/start` returns `{"attached": true}` when a session already exists, so
clicking a second mic never opens a second stream.

---

## 2. Permission is not recording state

Two separate things:

| Thing | Stored where | Changes when |
|---|---|---|
| Microphone permission (`mic`) | `data/settings.json` | only the Settings microphone control |
| Voice session state | memory (backend) | start / stop / cancel / errors |

`mic: true` means "JARVIS may use the microphone". It stays true while the
session is IDLE, LISTENING, TRANSCRIBING or SPEAKING. Voice state events never
write `settings.mic` (this was a defect in `host-adapter.js`; it now ignores
`jarvis:voice:state` for persistence).

`mic: false` blocks `POST /api/voice/start` with
`MIC_PERMISSION_DISABLED`.

Settings JSON is read tolerantly (optional UTF-8 BOM) and written as UTF-8
without BOM.

---

## 3. Devices

`GET`/`POST /api/voice/devices` lists real WASAPI input endpoints with id, name,
host API, channels, default sample rate and availability.

- Default on this PC: **Microphone Array (Realtek)** — 48 kHz, 2 channels.
- **Stereo Mix** is an output loopback, not a microphone; it is listed but not
  recommended.
- A Bluetooth headset (Noise Buds Nuvo) appears as 16 kHz mono when connected.

The selected device is passed as `device_id` on start and persisted by the UI.
Device ids can change after a reconnect; if the selected id is gone the start
fails with a clear error instead of silently switching devices.

---

## 4. Audio capture and conversion

```
WASAPI callback (48 kHz, stereo, int16)
        │
        ▼
channel mix to mono
        │
        ▼
63-tap windowed-sinc low-pass (anti-aliasing)
        │
        ▼
linear resample to 16 kHz
        │
        ▼
auto-gain: quiet far-field speech (RMS 80–1800) is lifted up to 6×,
           silence (peak < 400) is left alone
        │
        ▼
16 kHz mono int16 PCM → Vosk
```

Decimating 48 kHz straight to 16 kHz folds sibilants into the speech band and
makes Vosk hear "shh"/"the" instead of words, so the low-pass is mandatory.
Stereo is mixed, not relabelled. Buffers are bounded; the capture loop stops
and releases the stream on stop/cancel/error.

---

## 5. Streaming recognition

While a session is active the capture loop keeps feeding Vosk
(`AcceptWaveform`) and:

1. Publishes **partial** transcripts (`PartialResult`) for live display.
2. Uses Vosk endpointing to detect the end of an utterance (`Result`).
3. Publishes **one final** transcript (`FinalResult`) with a unique
   `transcript_id`.
4. Keeps listening until the user stops voice input.

The runtime deduplicates by `transcript_id`, so a final transcript is processed
exactly once even though every UI polls status.

### Model choice on this PC

| Model | Load | RAM | Decode speed (RTF) | Used live |
|---|---|---|---|---|
| `vosk-model-small-en-in-0.4` (54 MB) | 0.9 s | ~304 MB | 0.35 (≈3× faster than real time) | **yes** |
| `vosk-model-en-us-0.22-lgraph` (204 MB) | 2.9 s | ~524 MB | 1.8–2.1 (slower than real time) | no — too slow to stream here |

The large model is installed as an optional accuracy fallback and is only
selected automatically if the small models are missing. To force it:
`set VOSK_MODEL_PATH=C:\...\data\models\vosk-model-en-us-0.22-lgraph` before
starting JARVIS. Expect a lag between speech and transcript with it.

---

## 6. Wake word and command flow

Wake phrases (whole-token match, case-insensitive): `jarvis`, `jervis`, `javis`,
`jarvus`, optionally preceded by `hey` / `okay` / `ok`.

```
"hey jarvis"                    → armed, speaks "Yes, I'm listening."
"hey jarvis, what is the time"  → the remainder is routed immediately
"what is the time" (no wake)    → answered anyway (read-only intent)
"open notepad" after the ack    → routed while the command window is armed
```

Rules in `runtime._on_voice_transcript`:

- Echo guard: while JARVIS is speaking, a transcript is dropped only if it is
  similar (≥ 0.7) to the sentence JARVIS just spoke. Real speech that arrives
  during a reply is still processed, so an answer is never lost.
- Spoken replies are queued. If JARVIS is already talking, the next sentence
  waits instead of being silently skipped.
- Time/date questions are answered by the runtime in every mode, including
  Combat and Deep Research (they are read-only).
- Short forms `time`, `the time`, `date`, `the date` are accepted.
- **Mute**: saying `mute` (or `jarvis mute`, `stop talking`) immediately cuts
  off the current spoken reply and cancels the microphone session. It is
  checked before the echo guard, so it works even while JARVIS is talking.
  Typing `mute` in chat does the same. Click the mic to listen again.
- A transcript is never submitted by a UI — the runtime is the only consumer.
- In Combat and Deep Research the utterance is forwarded once to that mode
  (`MODE_VOICE_TRANSCRIPT` → host → iframe) instead of being run by the normal
  router.
- Mode changes ("switch to combat mode") are runtime-owned and do not restart
  the microphone.

### Self-correction

Before routing, `runtime._correct_transcript()` fixes recogniser near-misses
against a small canonical list of safe commands (similarity ≥ 0.75 for longer
phrases, ≥ 0.85 for short ones):

| Heard | Corrected to |
|---|---|
| what is thirteen | what is the time |
| what is the day | what is the date |
| jervis … | jarvis … (wake token kept) |
| switch to combat | switch to combat mode |
| open notpad | open notepad (app-name similarity ≥ 0.8) |

Free-form speech is never rewritten, so research questions and dictation pass
through unchanged. The raw transcript is kept in `last_result.raw_text` and
`corrected: true` marks a rewrite.

Vosk word confidences are averaged into `TranscriptionResult.confidence` (was
always 1.0), so low-confidence utterances can be told apart in diagnostics.

### What can be answered without the Stage 0.3 AI engine

- Time and date, by voice and by typing.
- Launching configured apps ("open notepad").
- Mode switching.
- Everything else returns an honest "no reasoning engine connected" result; no
  answer is fabricated.

---

## 7. Speech output

Order of preference:

1. **Piper neural voice** (`en_GB-alan-medium.onnx`, British male) — the
   single JARVIS voice. Synthesises a short sentence in ~0.5 s and plays it
   faster than real time. The model is warmed in a background thread at
   startup (~12 s, does not delay the window or `/api/health`). Generated
   audio is resampled to the playback device's sample rate and channel count.
2. **Windows SAPI** (`SAPI.SpVoice`) — fallback only, if the Piper model is
   missing or synthesis fails. Rate 3, ~1.9 s for a short sentence.

Playback sets `_voice_speaking_until`, which drives the echo guard. Playback
completion is published as `VOICE_PLAYBACK_COMPLETED`; a spoken "mute" purges
the current sentence and publishes `VOICE_PLAYBACK_STOPPED`.

Acknowledgement: "Yes, I'm listening." (works without any AI engine).

---

## 8. Stop vs cancel

- **Stop** finalizes the audio, finishes recognition and processes the command.
- **Cancel** discards the unfinished recording, stops the stream and submits
  nothing.

The Sidebar and the voice panel expose both as separate buttons.

---

## 9. Per-interface behaviour

### Normal Mode
`navMic`, `composerMic`, `voiceStartBtn` all call `Voice.toggle()`. Typed and
spoken commands enter the same runtime path. Voice answers appear in the chat
and are spoken.

### Sidebar
`sidebar-bridge.js` starts/stops/cancels the shared session, polls status, shows
partial and final transcripts and displays the command result. It never opens a
second stream and cleans up its poll timer when the sidebar closes.

### Combat Mode
`btnMic` (or `M`) posts `jarvis:voice-toggle` to the dashboard host, which
starts the shared session with `surface: "combat"`. The transcript is forwarded
to the Combat UI for review and approval; the demo executor is not used for
voice.

### Deep Research Mode
`btnResearchVoice` uses the same toggle. The final transcript populates the
research query field for review and submission. The research transport may
still be demonstration-only; that is reported honestly.

---

## 10. Diagnostics

`POST /api/voice/diagnostic` reports, separately:

- application permission (`mic`)
- selected device and availability
- audio provider, STT provider, TTS provider and their errors
- mock mode flag
- last transcript / partial / error / result
- session state

Use it first when voice misbehaves. If it shows real providers and no errors but
transcripts stay empty, the microphone is not receiving speech (check the Windows
input level and that the array is the default device).

---

## 11. Performance notes (this PC: i3, 4 GB RAM)

| Item | Before | Now |
|---|---|---|
| App startup (health ready) | ~28 s | ~6 s (Piper warms in background) |
| Short spoken reply | ~3.1 s | ~0.5 s synthesis + playback (Alan neural); SAPI fallback ~1.9 s |
| Typed time/date answer | n/a (refused) | instant |
| Models on disk | 469 MB total | ~114 MB small + 60 MB voice (plus optional 204 MB lgraph) |

Only one Vosk model and one Piper voice are loaded per process. The voice is
`en_GB-alan-medium` (British male, closest to the movie JARVIS).

---

## 12. Stage 0.3 contract

Typed and spoken input converge on the same runtime entry points:

```json
{
  "turn_id": "unique-id",
  "text": "user message",
  "source": "voice",
  "mode": "normal",
  "surface": "sidebar",
  "session_id": "session-id",
  "transcript_id": "unique-id",
  "timestamp": "ISO-8601"
}
```

The Stage 0.3 engine plugs into `runtime.send_message()` / `_route_voice_command()`
and returns text; voice delivery to Piper/SAPI is already wired, so no
voice-only implementation is needed.
