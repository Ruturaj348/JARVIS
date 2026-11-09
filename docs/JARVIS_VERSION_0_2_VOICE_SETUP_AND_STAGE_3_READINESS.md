# JARVIS Version 0.2 — Voice and Stage 0.3 Readiness

## Scope

Version 0.2 consolidates microphone input behind the `JarvisRuntime` voice session controller. The Normal Mode dashboard, sidebar, Combat Mode, and Deep Research Mode are clients of the same local voice session; they must not open separate microphone streams.

The Windows input provider uses the PortAudio Windows WASAPI host API through `sounddevice`. Vosk performs offline speech recognition. Piper performs offline speech synthesis. The sidebar close button is a fixed-size, centered control in the header grid.

**Hardware status:** the source package and automated tests can be checked in a non-Windows build environment, but physical Windows microphone capture, output-device playback, and WebView2 window placement must be tested on the user's Windows PC. A passing mock test is not a hardware pass.

## Windows installation

1. Extract the ZIP into a new folder, for example `Desktop\JARVIS_V0_2`.
2. Install 64-bit Python and ensure `python` or the Python Launcher (`py`) is on PATH. Use 64-bit Python 3.11, 3.12 or 3.13. If pip reports that a native dependency has no compatible wheel for your interpreter, use a supported 64-bit Python version in a project virtual environment rather than weakening or skipping the dependency.
3. Run `install_voice_dependencies.bat` from the project root. It creates a project-local `.venv` and installs dependencies from `requirements.txt` there.
4. Download and extract an offline Vosk model from <https://alphacephei.com/vosk/models>. The default English model expected by the runtime is `vosk-model-small-en-us-0.15`. Place the extracted directory at:

   `data\models\vosk-model-small-en-us-0.15\`

   The directory should contain the model's `am`, `conf`, `graph` and related files (not an extra nested copy of the same directory).
5. Download a Piper voice and its matching `.onnx.json` configuration from <https://huggingface.co/rhasspy/piper-voices>. The default documented voice is `en_US-lessac-medium`. Place both files at:

   `data\models\piper\en_US-lessac-medium.onnx`

   `data\models\piper\en_US-lessac-medium.onnx.json`
6. The runtime checks those default locations. Alternatively, set `VOSK_MODEL_PATH` to the extracted Vosk model directory and `PIPER_MODEL_PATH` to the Piper `.onnx` file. Restart JARVIS after changing environment variables.
7. Open JARVIS Settings and explicitly enable Microphone access. The permission remains opt-in; this package does not grant it silently.
8. Check Windows **Settings → Privacy & security → Microphone** and ensure microphone access and desktop-app access are enabled. Check **Settings → System → Sound → Input** and confirm the selected device's input meter responds.
9. Run `verify_voice_install.bat` to inspect the installed modules, Windows WASAPI endpoint, and model paths.
10. Run `test_microphone_capture.bat` and follow its prompt. It captures a short test in memory and reports bytes/duration; it does not save an audio recording. Speak only after pressing Enter. Close other applications that may exclusively occupy the microphone if capture cannot start.
11. Start JARVIS using `start_jarvis.bat`.

The Vosk and Piper model files are not bundled in this source ZIP. They must be downloaded separately. Microphone input uses the WASAPI host API; audio output also uses the default WASAPI playback endpoint. The basic microphone recognition path is English with the default model. Hindi/Marathi recognition requires installing and configuring compatible models; do not assume the English model recognizes those languages.

## Voice behavior

- Enable the microphone explicitly in Settings.
- Start the microphone from Normal Mode, Sidebar, Combat Mode, or Deep Research Mode.
- The runtime owns the single physical capture session. Another surface attaches to the active session rather than opening a second stream.
- Say `Jarvis`, `Hey Jarvis`, `Okay Jarvis`, or `OK Jarvis` as a complete utterance. The runtime should acknowledge `Yes, I'm listening.` If Piper is installed and the Windows output endpoint works, that acknowledgement is synthesized and played locally.
- Say a command in the next utterance. In the current Normal Mode integration, only already-implemented simple app-launch intents are executed directly. Other commands are delivered to the shared input/message path; the Stage 0.3 reasoning engine is not part of Version 0.2.
- In Combat Mode, recognized text is placed into the mode's command field for review. The voice subsystem does not bypass task approval or safety controls.
- In Deep Research Mode, recognized text is placed into the research query field for review. The research transport in this version is demonstration-only; this is not evidence of live research capability.
- Stop finalizes the active stream. Cancel discards it. Do not use Cancel as a substitute for Stop.

## Diagnostics

The local endpoint `/api/voice/diagnostic` reports the runtime's provider IDs, configured models, Windows/WASAPI availability, endpoint enumeration, and whether physical capture has actually been verified. Model files existing on disk or a provider object being created do not prove a successful recording.

`verify_voice_install.bat` checks installation and model placement. `test_microphone_capture.bat` checks a short real capture. Neither test runs automatically at startup or stores audio.

## Stage 0.3 readiness contract

Version 0.2 provides a common input contract for a later reasoning engine:

- `USER_MESSAGE`: normalized text input (typed or voice-originated).
- `VOICE_TRANSCRIPT_READY`: final transcript metadata, including transcript ID, sequence, mode and source.
- `MODE_VOICE_TRANSCRIPT`: mode-targeted voice text for the active Combat/Deep Research interface.
- `MODE_COMMAND_RECEIVED`: mode UI command/query event.

Stage 0.3 should subscribe to the shared input path, assign one turn ID per accepted user input, preserve active-mode context, deduplicate transcript IDs, and publish a response event consumed by Normal Mode and Sidebar. Response text may then be passed to Piper. This version does **not** contain the Stage 0.3 reasoning engine and does not claim to answer arbitrary questions autonomously.

## Acceptance checklist

- [ ] Windows dependency installation succeeds.
- [ ] The configured Vosk model loads.
- [ ] The configured Piper model loads.
- [ ] WASAPI lists the intended microphone.
- [ ] Short physical microphone capture returns non-empty audio.
- [ ] `Hey Jarvis` is transcribed and wake detection triggers.
- [ ] The spoken acknowledgement is audible on the selected output device.
- [ ] A following supported command is routed once.
- [ ] Normal Mode and Sidebar show the same session/transcript state.
- [ ] Combat Mode receives the transcript in its command input.
- [ ] Deep Research Mode receives the transcript in its query input.
- [ ] Switching modes does not create a second capture stream.
- [ ] Sidebar X closes the sidebar and is visually centered/aligned in the header.
- [ ] Stage 0.3 input/response integration is documented.

Do not mark physical hardware acceptance complete until these tests pass on the target Windows computer.
