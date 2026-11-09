JARVIS Version 0.2 — Microphone Permission Hotfix

ROOT CAUSE
The Normal Mode voice UI emits jarvis:voice:state for states such as ARMING, LISTENING, TRANSCRIBING, IDLE and ERROR. The host adapter incorrectly translated every state except LISTENING into /api/action mic active=false. That action persists data/settings.json, so starting the microphone could turn microphone permission off again.

PATCH
Replace:
src/jarvis_frontend/ui/js/host-adapter.js

with the file at the same path in this archive. The patch makes voice-session state informational only. The /api/voice/* API controls capture lifecycle. Only the explicit microphone permission setting should change the persisted mic permission.

IMPORTANT
This patch intentionally does not include or overwrite data/settings.json. Preserve your existing settings and set mic=true after applying the patch using the PowerShell command below.

PowerShell (run from the JARVIS project root):
$path = Join-Path (Get-Location) 'data\settings.json'
$s = Get-Content $path -Raw | ConvertFrom-Json
$s.mic = $true
$enc = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText((Resolve-Path $path), ($s | ConvertTo-Json -Depth 20), $enc)

Then completely stop JARVIS and restart it. Verify data/settings.json still says true after startup and after clicking the microphone once.

REGRESSION TEST
A source-level regression test is included at tests/unit/test_frontend_ui_source.py. It ensures voice lifecycle state cannot write microphone permission false.

This patch does not certify Vosk transcription, Piper playback, or full end-to-end voice operation. Those require separate runtime tests.
