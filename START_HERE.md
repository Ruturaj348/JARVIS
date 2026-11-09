# JARVIS Version 0.2.3 — Start Here

This is the Version 0.2.3 source package. It contains the consolidated local voice-session architecture for Normal Mode, the Sidebar, Combat Mode and Deep Research Mode, persistent conversation sessions, the sidebar close/minimize and keyboard-focus repair, and the mode overlay control cleanup.

## Important before first launch

This ZIP contains source code and setup scripts, **not the offline speech models**. Real voice recognition and speech output are not ready until you install the Windows dependencies and put the Vosk/Piper model files in the documented folders. The code cannot be hardware-certified from this package alone.

## Install on Windows

1. Extract this ZIP to a new folder such as `Desktop\\JARVIS_VERSION_0_2`.
2. Open that folder.
3. Run `install_voice_dependencies.bat`.
4. Follow `docs/JARVIS_VERSION_0_2_VOICE_SETUP_AND_STAGE_3_READINESS.md` to download the Vosk and Piper models and place them in `data\\models`.
5. Open JARVIS Settings and explicitly enable Microphone access. JARVIS creates `data/settings.json` on first run; microphone access is off by default until you enable it in Settings.
6. Check Windows microphone privacy settings and confirm that the input meter moves for the selected device.
7. Run `verify_voice_install.bat`.
8. Run `test_microphone_capture.bat` and complete the short in-memory recording test.
9. Run `start_jarvis.bat`.

## Voice controls

The Normal Mode header/composer/voice panel, Sidebar, Combat Mode and Deep Research Mode all use one local backend voice session. Switching a surface does not create a second physical microphone stream. The backend performs Vosk transcription and whole-token wake-word handling. Combat and Deep Research interfaces receive recognized text in their input areas; they do not auto-execute mode actions or claim that their demonstration engines are live AI services.

## Version 0.2.3 vs Stage 0.3

Version 0.2.3 provides the voice, microphone, wake-word, shared-input and conversation-session integration layer. Stage 0.3 is the next separate implementation stage for the AI reasoning/thinking engine. The existing runtime is deliberately honest when that engine is not connected; it does not fabricate answers.

## Verification note

The included source was checked with Python compilation, JavaScript syntax validation and the automated test suite in the build environment. The build environment is not the target Windows machine, so physical WASAPI capture, Vosk recognition with your downloaded model, Piper playback and native WebView2 window alignment still require the manual Windows acceptance steps in the setup guide.

## Startup entry point

`start_jarvis.bat` opens `scripts\open_dashboard.py`. That launcher starts the backend through the included root-level `run_jarvis.py --serve-only` entry point. The same root entry point is used by the Windows activation bootstrap. Do not delete or move `run_jarvis.py`.
