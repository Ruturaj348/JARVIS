# Microphone permission hotfix — UTF-8 BOM settings files

## Root cause

Windows PowerShell 5.1 writes a UTF-8 byte-order mark (BOM) when using
`Set-Content -Encoding UTF8`. The Version 0.2 runtime previously read JSON using
plain `utf-8` and silently substituted defaults when parsing failed. As the
default microphone permission is false, the runtime then reported:

`Microphone access is disabled in JARVIS Settings.`

## Code fix

The runtime now reads JSON with `utf-8-sig`, which accepts both BOM and
non-BOM UTF-8 JSON. A regression test covers a BOM-prefixed settings file.

## Repair the current installation

From the JARVIS project root, close all JARVIS windows and backend processes,
then run:

```powershell
@'
import json
from pathlib import Path
p = Path("data/settings.json")
data = json.loads(p.read_text(encoding="utf-8-sig"))
data["mic"] = True
p.write_text(json.dumps(data, indent=2), encoding="utf-8")
print("mic =", data["mic"])
print("UTF-8 BOM present =", p.read_bytes().startswith(b"\xef\xbb\xbf"))
'@ | .\.venv\Scripts\python.exe -
```

Expected: `mic = True` and `UTF-8 BOM present = False`. Restart JARVIS afterward.
