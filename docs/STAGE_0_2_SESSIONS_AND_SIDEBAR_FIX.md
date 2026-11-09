# JARVIS v0.2 — Conversation Sessions & Sidebar Focus Fix

Date: 2026-11-09
Build: `JARVIS_VERSION_0_2_SESSIONS_FINAL.zip`
Status: **COMPLETE**

## What this stage does

1. Replaces the Normal Mode "News & Insights" panel with a real,
   persistent **Conversations** panel.
2. Disables automatic news notifications everywhere by default, and makes
   the setting authoritative in the backend (only news-originated notices
   are filtered).
3. Fixes typing in the native sidebar: the overlay window can now take
   keyboard focus when the user clicks it, without ever stealing focus
   when it opens.

Nothing was rebuilt or rewritten. Voice, the X (close) button, native
minimize/compact, window arrangement and all existing panels keep working.

## 1. Conversations panel

The right column panel (`#panelSessions`) lists conversations newest
first, grouped by **Today / Yesterday / Previous 7 days / Older**.

- **Search** — debounced server-side search over the title, preview and
  the first ~4000 characters of messages.
- **Open** — clicking a conversation loads its latest 50 messages into the
  composer and makes it the active session. "Load earlier messages" pages
  backwards through older messages (50 at a time) without reloading the
  page.
- **New** — the `+` button starts a new empty conversation.
- **Rename / Delete** — per-row actions; delete asks for confirmation
  (when "Ask for confirmation before deleting" is on). Deleting never
  touches any other conversation.
- **View All** — a dialog with its own search and the full list.
- On dashboard load the active conversation is restored into the composer,
  so "continue where I left off" works after a restart.

### Storage

One JSON index plus one file per conversation, matching the existing
runtime JSON style (atomic tmp + replace, no new dependency, no second
database):

```
data/sessions_index.json      # version, activeId, searchable summaries
data/sessions/<id>.json       # id, version, title, mode, timestamps, messages
```

- Index entries: `id`, `title`, `createdAt`, `updatedAt`, `mode`,
  `messageCount`, `preview`, `searchText`.
- Messages: `{id, role, text, ts}` with roles `user`, `assistant`,
  `system`.
- Writes happen only on first use, so a fresh install creates no files
  until there is a real conversation.
- A missing or corrupt index is rebuilt from the per-conversation files;
  conversations are never silently hidden or deleted.
- Message timestamps are kept strictly increasing per conversation
  (Windows clock granularity is ~15.6 ms), so "load earlier" pagination
  cannot skip messages that share a timestamp.
- Session ids are validated (`^[A-Za-z0-9_-]{6,64}$`) before any path is
  built, so a crafted id cannot escape `data/sessions/`.

### Automatic titles

The first user message becomes the title (whitespace-collapsed, 60
characters max, ellipsis when longer). No external AI call is made for
titles.

### API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/sessions?q=&limit=&offset=` | List/search summaries |
| `GET` | `/api/sessions/<id>?limit=&before=` | One conversation + message page |
| `POST` | `/api/action` `sessions_new` | Create and activate a conversation |
| `POST` | `/api/action` `sessions_activate` | Make a conversation active |
| `POST` | `/api/action` `sessions_rename` | Rename |
| `POST` | `/api/action` `sessions_delete` | Delete |
| `POST` | `/api/action` `send_message` | Persist a turn (`session_id` optional) |

`send_message` appends the user message, produces the reply, appends the
assistant reply, and returns `sessionId`. An empty message is rejected
with `ValueError` (HTTP 400). Pagination limits are clamped
(20/100 for lists, 50/200 for messages).

## 2. News notifications off by default

- `DEFAULT_SETTINGS["newsNotificationsEnabled"] = False`.
- `JarvisRuntime.add_notification(..., source="news")` returns a
  `{"suppressed": True}` result and queues nothing while the setting is
  off. Notifications from every other source (reminders, errors, voice,
  system) are unchanged.
- Settings → "News notifications" writes the preference to the backend
  through `POST /api/action {action:"settings", key:"newsNotificationsEnabled", value}`.
- The old dashboard news toast is gone with the panel; the news backend
  (`snapshot()["news"]`, `news_feed` capability) is untouched for
  compatibility with existing tests and any future opt-in.

## 3. Sidebar typing / focus fix

**Root cause:** the native overlay window was created with
`WS_EX_NOACTIVATE`. A window with that extended style can never become
the foreground window, so WebView2 never received OS keyboard focus.
Clicks inside the page still worked, but typing went to whichever
application was active before, and Enter went there too.

**Fix:** `sidebar_overlay.py` now applies `_apply_activatable()`, which
clears `WS_EX_NOACTIVATE`. Opening the sidebar still does **not** steal
focus: it is shown with `SW_SHOWNA` and positioned with
`SWP_NOACTIVATE`. The user's click activates the window, WebView2 gets
the keyboard, and typing/Enter work. The page's 200 ms `focusInput()`
only sets DOM focus; it does not fight the OS.

Verified live: the overlay window's extended style was read back as
`0x50008` (layered + tool window + topmost) with **no** `0x08000000`
bit. A real click in the sidebar input followed by typed text and Enter
produced a user message and an assistant reply in both the sidebar and
`data/sessions/`, and the turn was persisted.

## Files changed

| File | Change |
| --- | --- |
| `src/jarvis_frontend/sessions.py` | **New** `SessionStore` (index, per-session files, search, pagination, rename/delete, auto-title) |
| `src/jarvis_frontend/runtime.py` | Sessions integration, `newsNotificationsEnabled`, `send_message` persistence, session actions, `sessionsActiveId` |
| `src/jarvis_frontend/server.py` | `GET /api/sessions`, `GET /api/sessions/<id>` |
| `src/jarvis_frontend/sidebar_overlay.py` | `_apply_activatable` (clear `WS_EX_NOACTIVATE`), call sites and comments |
| `src/jarvis_frontend/ui/index.html` | Conversations panel, `i-chat` icon, sessions script, "load earlier" button, news script removed |
| `src/jarvis_frontend/ui/js/sessions.js` | **New** panel controller (list, search, open, new, rename, delete, View All, pagination) |
| `src/jarvis_frontend/ui/js/composer.js` | `loadConversation`, `prependConversation`, `clearConversation`; session refresh after a reply |
| `src/jarvis_frontend/ui/js/host-adapter.js` | Sends `session_id`, adopts the returned session, refreshes the list |
| `src/jarvis_frontend/ui/js/app.js` | Boots `J.Sessions` instead of `J.News`; capability list updated |
| `src/jarvis_frontend/ui/js/core.js` | Local default `newsNotificationsEnabled: false` |
| `src/jarvis_frontend/ui/js/quickActions.js` | News-notification toggle wired to the backend; obsolete sample-news toggle removed |
| `src/jarvis_frontend/ui/css/panels.css` | Conversations panel and composer "load earlier" styles |
| `tests/unit/test_sessions.py` | **New** store + runtime integration tests (22) |
| `tests/unit/test_sidebar_overlay_host.py` | Focus-style regression tests |
| `tests/unit/test_sidebar_lifecycle.py` | Updated for `_apply_activatable` |

## Verification (all actually run)

- Unit/integration subset:
  `test_sidebar_runtime.py`, `test_frontend_runtime.py`,
  `test_runtime_actions.py`, `test_sessions.py`,
  `test_sidebar_overlay_host.py`, `test_sidebar_lifecycle.py`,
  `test_sidebar_css.py`, `test_frontend_ui_source.py`
  → **113 passed**.
- Browser sidebar suite (`ui/tests/index.html`, headless Chrome):
  **28 / 28 passed**.
- Live runtime on `127.0.0.1:8765`:
  - `GET /api/sessions` → `total=0` on a clean store.
  - `sessions_new` → `activeId`; `send_message "what time is it"` →
    `sessionId`, local time answer; `GET /api/sessions/<id>` →
    2 messages, correct title; search found it; delete removed it.
  - Dashboard loaded in headless Chrome: Conversations panel present,
    empty state rendered, **no** News & Insights panel, stored
    conversation rendered as a row, and its messages restored into the
    composer log.
- Live sidebar:
  - Clicked the input, typed "focus check from overlay 7391", pressed
    Enter → the message and reply appeared in the sidebar **and** were
    stored in `data/sessions/`.
  - X closed the window (`/state` → `open:false`).
  - Minimize shrank the native window to `264x80` at `(1656,0)`;
    restore returned `380x1030` at `(1540,0)`.
  - Overlay extended style has no `WS_EX_NOACTIVATE`.

## Known limits / not in scope

- The sidebar's own chat view still does not list conversation history;
  sessions are managed from the dashboard Conversations panel.
- Search is a case-insensitive substring match, not fuzzy or semantic.
- No conversation is ever deleted automatically; growth is bounded only
  by the user.
- Full `pytest -q` still hangs on real microphone access; only the
  relevant subsets above were run, which is the project's established
  practice.
- Vosk/Piper model files are not included in the source archive.

## Rollback

Pre-edit copies of the original files are in
`%LOCALAPPDATA%\Temp\opencode\jarvis_backup_v0_2` (runtime.py,
server.py, sidebar_overlay.py, index.html, app.js, composer.js, core.js,
host-adapter.js, quickActions.js, panels.css). New files
(`sessions.py`, `sessions.js`, this document) can simply be removed.
Conversation data lives only in `data/sessions_index.json` and
`data/sessions/`; deleting those two paths resets conversation history
without touching settings or any other user data.
