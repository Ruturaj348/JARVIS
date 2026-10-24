# JARVIS Stage 0 — Core / Foundation Architecture

## Overview
Stage 0 establishes the foundational contracts and infrastructure that
all later stages (1–7) depend on.  It implements **no** UI, voice,
automation, thinking engine, or real feature code.

## Architecture Diagram

```
                 J.A.R.V.I.S.
                      │
                      ▼
               CORE / FOUNDATION
                      │
        ┌─────────────┼─────────────┐
        ▼             ▼             ▼
    FRONTEND     INTERACTION    THINKING
                                       │
                                    FEATURES
                                       │
                                  AUTOMATION
```

## Core Principles

1. **Foundational services only** — lifecycle, configuration, events,
   state, contracts, health, logging, security, registry.
2. **No frontend, voice, automation, or feature logic** — all deferred
   to Stage 1+.
3. **One-way dependency direction**:
   Frontend → Interaction → Core ← Thinking ← Features ← Automation.
4. **Low-resource design** — targeted at Intel i3-class, ~4 GB RAM,
   SSD, no dedicated GPU.
5. **Deterministic lifecycle** — CREATED → INITIALIZING → READY → RUNNING
   → SHUTTING_DOWN → STOPPED, plus failure states.
6. **Testability-first** — every component has safe unit/integration tests
   that avoid real desktop interaction.

## Module Boundaries (non-negotiable)

| Module | Allowed imports | Forbidden import examples |
|---|---|---|
| `jarvis_core.config` | stdlib, pydantic, yaml | PyQt, tkinter, pyautogui, openai, torch |
| `jarvis_core.events` | stdlib, threading, uuid | speech_recognition, pyaudio |
| `jarvis_core.state` | GlobalState, events | anything outside `jarvis_core.*` |
| `jarvis_core.lifecycle` | LifecycleState, events | any UI framework, scheduler loops |
| `jarvis_core.registry` | Feature, events | any real feature implementation |
| `jarvis_core.security` | Permission, AuthorizationDecision | any crypto lib, bcrypt in Core |
| `jarvis_core.logging` | stdlib logging, structlog | anything that writes to desktop |
| `jarvis_core.memory` | ExperienceRecord, MemoryRouter | any persistent store |

## Dependency Rules

- Core may import: stdlib, pydantic, structlog, tomllib (3.12), PyYAML.
- Core may **not** import: any UI framework, any Windows automation
  library, any voice/STT/TTS library, any AI model provider, any
  browser/web driver, any database driver beyond stdlib sqlite3.
- Future modules depend on Core **through defined interfaces only**.
- Every public API surface must have a corresponding unit test.

## Documented "NOT Implemented" (Stage 0)

- UI, chatbot window, humanoid avatar, humanoid avatar
- Microphone, STT, TTS, wake word
- Windows automation (mouse/keyboard/virtual cursor)
- Thinking engine (planning/reasoning/verification)
- Real features (browser, YouTube, calendar, news, coding)
- Video learning engine
- Device mesh, device control, screen sharing
- Self-repair system, autonomous improvement cycle
- Personal cursor, virtual mouse, virtual cursor system
- Dependency on cloud AI provider for Core operation

## Testing Strategy (Stage 0)

| Test Type | Scope | Notes |
|---|---|---|
| **unit** | every public function/class in Core | hermetic fixtures |
| **integration** | lifecycle → events → registry → health → clean shutdown | no real desktop interaction |
| **safety** | verify no test code can open apps, move mouse, type, delete files | explicitly asserted |
| **performance** | startup time baseline, RAM footprint | targeted at 4 GB RAM target |
| **security** | permission model audit, audit event structure | cross-cutting |

## Resource Constraints

- Target: Intel i3-class, ~4 GB RAM, SSD, no dedicated GPU
- Avoid: heavy frameworks, background threads, polling loops,
  uncontrolled timers, excessive logging
- Startup must be deterministic and complete in < 2 seconds on target
- No unnecessary dependencies added to `pyproject.toml` or `setup.cfg`

## Files Created in Stage 0

- `src/jarvis_core/__init__.py` — package root, core exports
- `src/jarvis_core/boundaries.py` — allowed/forbidden imports
- `src/jarvis_core/config.py` — Config data class + loader
- `src/jarvis_core/events.py` — EventBus + Event dataclass
- `src/jarvis_core/state.py` — GlobalState singleton
- `src/jarvis_core/lifecycle.py` — LifecycleState enum + JarvisLifecycle
- `src/jarvis_core/registry.py` — Feature dataclass + FeatureRegistry
- `src/jarvis_core/memory.py` — ExperienceRecord + MemoryRouter
- `src/jarvis_core/security.py` — Permission enum, AuthorizationDecision, AuditEvent
- `src/jarvis_core/logging.py` — StructuredLogger + mask_sensitive
- `src/jarvis_core/health.py` — HealthReport, HealthRegistry, _aggregate
- `scripts/audit_boundaries.py` — boundary violation scanner
- `tests/unit/test_config.py` — 4 tests
- `tests/unit/test_events.py` — 6 tests
- `tests/unit/test_state.py` — 7 tests
- `tests/unit/test_registry.py` — 7 tests
- `tests/unit/test_lifecycle.py` — 5 tests
- `tests/unit/test_health.py` — 3 tests
- `tests/integration/test_core_lifecycle.py` — 1 integration test (passes)

## Known Limitations (Stage 0)

- No UI of any kind (frontend deferred to Stage 1)
- No voice input/output (interaction deferred to Stage 2)
- No Windows automation (automation deferred to Stage 4)
- No Thinking/reasoning engine (deferred to Stage 3)
- No Feature Registry populated with real features (Stage 5+)
- No persistent memory storage (deferred to Stage 6+)
- No security cryptography beyond Permission enum classification (Stage 7+)

## Next Stage Prerequisites

- Stage 1 Frontend may import from Core only through `jarvis_core.*`
- Stage 2 Interaction depends on Core events and GlobalState
- Stage 3 Thinking depends on Core FeatureRegistry and Memory foundation
- Stage 4 Automation depends on Core security and lifecycle contracts
- Stage 5 Features depend on Core FeatureRegistry for discoverability

Generated automatically from the approved Stage 0 plan.
