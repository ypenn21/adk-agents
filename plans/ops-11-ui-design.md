# Feature Implementation Plan: OPS-11 — Create UI

## 📋 Todo Checklist
- [x] Task 1: Complete the modern chat UI template in `adk_bug_ticket_agent/templates/adk_agent/interact.html` (CSS design system with light/dark mode, header theme toggle & new-chat action, scrollable message history, typing indicator, auto-resizing chat input box + send button, jQuery 3.7.1 AJAX integration with `/agent/interact/`, Marked.js markdown rendering).
- [x] Task 2: Verify Django MVC routing in `adk_bug_ticket_agent/views.py`, `adk_bug_ticket_agent/urls.py`, and `web/urls.py` (confirm `GET` serves `adk_agent/interact.html` and `POST` matches `openapi.yaml`).
- [x] Task 3: Add automated Django template & endpoint tests in `tests/test_ops11_ui.py`.
- [ ] Task 4: Run `uv run pytest tests/test_ops11_ui.py`, start the Django dev server, and run `curl` sanity tests against `/`, `/agent/`, `/agent/interact/`, and `/agent/chat/`.

## 🔍 Analysis & Investigation

### Codebase Structure
- `adk_bug_ticket_agent/templates/adk_agent/interact.html` — Existing partial HTML template (41 lines). Contains `<html lang="en" data-theme="light">`, empty FOUC-prevention `<script>`, Google Fonts (`Inter`), jQuery 3.7.1 CDN, Marked.js CDN, and the start of `<header>` (unclosed). Missing `<style>`, theme toggle, chat container, input bar, and jQuery client script.
- `adk_bug_ticket_agent/views.py` — Implements async view `interact_with_agent(request)` decorated with `@csrf_exempt`. Handles `POST` (validates `appName`, `userId`, `sessionId`, `newMessage.parts[0].text`, invokes ADK `Runner`, returns `{content: {parts: [{text}], role: "model"}, timestamp}` or `400`/`405`/`500`/`504`) and `GET` (renders `'adk_agent/interact.html'`).
- `adk_bug_ticket_agent/urls.py` — Maps `""` (`interact_root`), `"interact/"` (`interact_with_agent`), and `"chat/"` (`chat`) to `views.interact_with_agent`.
- `web/urls.py` — Root URLconf mapping `"admin/"`, `""` (`root`), and `"agent/"` (`include("adk_bug_ticket_agent.urls")`).
- `web/settings.py` — Django 5.x settings with `APP_DIRS = True` for templates, `adk_bug_ticket_agent` in `INSTALLED_APPS`, `WhiteNoiseMiddleware`, and `DEBUG = False`, `ALLOWED_HOSTS = ['*']`.
- `openapi.yaml` — Defines the OpenAPI 3.0.0 contract for `GET /agent/interact/` (`text/html`) and `POST /agent/interact/` (`application/json`).
- `manage.py` — Sets `DJANGO_SETTINGS_MODULE=web.settings` and `DJANGO=true`.

### Current Architecture
- Monolithic Django MVT application. `web/urls.py` and `adk_bug_ticket_agent/urls.py` already expose the chat view at `/`, `/agent/`, `/agent/interact/`, and `/agent/chat/`.
- Inline CSS and JS inside `interact.html` avoid extra static-file collection steps while `DEBUG = False` with `CompressedManifestStaticFilesStorage` is active.
- Client manages `userId` and `sessionId` (persisted in `localStorage`) so conversation history persists across reloads via ADK `session_service`.

### Dependencies & Integration Points
- **jQuery 3.7.1 CDN** (`https://code.jquery.com/jquery-3.7.1.min.js`) — Already loaded in `interact.html`; used for DOM manipulation, event binding, and `$.ajax` POST requests to `/agent/interact/`.
- **Marked.js CDN** (`https://cdn.jsdelivr.net/npm/marked/marked.min.js`) — Already loaded in `interact.html`; used to render assistant Markdown responses cleanly.
- **Google Fonts (`Inter`)** — Already loaded in `interact.html`.
- **OpenAPI Spec (`openapi.yaml`)** — Exact request/response schema for `POST /agent/interact/`.

### Considerations & Challenges
- **No Static Build Step Required**: Keep CSS and JavaScript inline inside `adk_bug_ticket_agent/templates/adk_agent/interact.html` so Django renders the complete UI immediately even with `DEBUG = False` and WhiteNoise manifest storage.
- **Dark Mode FOUC Prevention**: Populate the inline `<head>` script to read `localStorage.getItem('theme')` (falling back to `window.matchMedia('(prefers-color-scheme: dark)').matches`) and set `document.documentElement.setAttribute('data-theme', theme)` before first paint.
- **XSS Safety**: Escape user messages via `.text()` before appending to the DOM. For assistant Markdown responses rendered with `marked.parse()`, configure safe link/HTML handling (or sanitize output if untrusted HTML tags appear).
- **ADK / Django Separation**: No changes are needed inside `adk_bug_ticket_agent/agent.py` or `adk_bug_ticket_agent/tools/`. Keep ADK agent code free of Django imports.
- **Timeout Handling**: The backend `AGENT_INTERACTION_TIMEOUT` defaults to `110` seconds (`504` on timeout). Set `$.ajax` timeout to `120000` ms so the client cleanly surfaces backend `504` JSON errors.
- **Accessibility & Keyboard UX**: Support `Enter` to send, `Shift+Enter` for newline, `aria-label` on icon buttons, and disable input/button while a request is in flight.

### Resolved Design Decisions
None — all paths were clear from the OPS-11 ticket description, `openapi.yaml`, and existing codebase exploration.

## 📐 Technical Specification & Design

### Component Architecture
1. **Head & Theme Bootstrap**:
   - Inline script sets `data-theme="dark"` or `data-theme="light"` on `<html>` immediately from `localStorage` or system preference.
2. **Design System (CSS Custom Properties)**:
   - `:root` / `[data-theme="light"]` and `[data-theme="dark"]` variables for background, surface, border, text, muted text, primary accent, user bubble, assistant bubble, error bubble, and shadows.
   - Responsive full-viewport flex column layout (`100dvh`): sticky header, scrollable chat area (`max-width: 860px` centered), and sticky bottom composer bar.
3. **Header Bar**:
   - Existing robot brand icon, `IT Bug Assistant` title, and green `Online` status pill.
   - Action buttons on the right: **New Chat** (generates a new `sessionId` and resets messages to the welcome state) and **Theme Toggle** (switches `light`/`dark`, swaps sun/moon SVG icon, persists to `localStorage`).
4. **Message Stream & Welcome State**:
   - Initial welcome card with brief prompt suggestions (clicking a chip populates and sends the message).
   - User bubbles (right-aligned, accent fill, plain text via `.text()`).
   - Assistant bubbles (left-aligned, surface fill, Markdown rendered via `marked.parse()`).
   - Animated 3-dot typing indicator while awaiting `POST /agent/interact/`.
   - Error banner/bubble displaying server `error` message for `400`, `405`, `500`, `504`, or network failures.
5. **Composer Bar**:
   - Auto-resizing `<textarea id="message-input">` with placeholder `"Describe a bug or ask for IT support..."`.
   - Primary `<button id="send-button" type="submit">` with paper-plane icon and disabled/loading state.
6. **jQuery Client Logic**:
   - Constants: `API_ENDPOINT = '/agent/interact/'`, `APP_NAME = 'AgentBugAssistant'`.
   - Session management: `getUserId()` and `getSessionId()` stored in `localStorage`.
   - `sendMessage()` builds the exact OpenAPI JSON payload, appends user bubble, shows typing indicator, sends `$.ajax` POST, renders `response.content.parts[0].text`, and restores input state in `complete`.

### Mermaid Diagram
```mermaid
sequenceDiagram
    participant U as User Browser (jQuery)
    participant D as Django (views.interact_with_agent)
    participant A as ADK Runner & SessionService

    U->>D: GET /agent/interact/ (or /, /agent/, /agent/chat/)
    D-->>U: 200 OK (adk_agent/interact.html)
    Note over U: Inline script applies saved/OS data-theme<br/>jQuery initializes userId & sessionId
    U->>D: POST /agent/interact/ {appName, userId, sessionId, newMessage, streaming: false}
    D->>A: get_session / create_session + runner.run_async()
    A-->>D: Final model text event
    D-->>U: 200 OK {content: {parts: [{text}], role: "model"}, timestamp}
    Note over U: Marked.js renders response bubble & scrolls to bottom
```

### Schemas & Models
No database schema or Django model changes are required.

**POST `/agent/interact/` Request Payload (per `openapi.yaml`):**
```json
{
  "appName": "AgentBugAssistant",
  "userId": "user_<id>",
  "sessionId": "session-<uuid>",
  "newMessage": {
    "role": "user",
    "parts": [{ "text": "Hello, how can you help me?" }]
  },
  "streaming": false
}
```

**POST `/agent/interact/` Response Payload (`200 OK`):**
```json
{
  "content": {
    "parts": [{ "text": "Assistant response..." }],
    "role": "model"
  },
  "timestamp": 1734800000.123
}
```

**Error Response Payload (`400` / `405` / `500` / `504`):**
```json
{
  "error": "Descriptive error message"
}
```

### API & Code Signatures
No backend Python signatures need to change. Existing endpoints verified:
- `GET /` -> `adk_bug_ticket_agent.views.interact_with_agent` -> `200 text/html`
- `GET /agent/` -> `adk_bug_ticket_agent.views.interact_with_agent` -> `200 text/html`
- `GET /agent/interact/` -> `adk_bug_ticket_agent.views.interact_with_agent` -> `200 text/html`
- `GET /agent/chat/` -> `adk_bug_ticket_agent.views.interact_with_agent` -> `200 text/html`
- `POST /agent/interact/` -> `adk_bug_ticket_agent.views.interact_with_agent` -> `200 application/json`

## 📝 Step-by-Step Implementation Steps

1. **Step 1: Complete `adk_bug_ticket_agent/templates/adk_agent/interact.html`**
   - **Files to modify**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Fill the `<head>` FOUC-prevention script to read `localStorage.getItem('theme')` / `prefers-color-scheme` and set `data-theme`.
     - Add inline `<style>` with `:root` / `[data-theme="dark"]` variables, modern typography (`Inter`), header bar styling, message bubbles, markdown prose styling, typing indicator keyframes, prompt suggestion chips, composer bar styling, and responsive mobile tweaks.
     - Close `<header>` properly and add `.header-actions` with `#new-chat-btn` and `#theme-toggle-btn`.
     - Add `<main id="chat-container">` containing `#welcome-state` (with 3 clickable suggestion chips) and `#messages`.
     - Add `<footer>` with `<form id="chat-form">`, `<textarea id="message-input">`, and `<button id="send-button" type="submit">`.
     - Add inline jQuery `<script>` implementing theme toggle, auto-resize textarea, `Enter` vs `Shift+Enter` handling, `localStorage` session/user ID generation, `$.ajax` POST to `/agent/interact/` matching `openapi.yaml`, Markdown rendering via `marked.parse()`, error display, and `New Chat` reset.
   - **Implementation Notes**: Keep `jQuery 3.7.1` and `Marked.js` CDN `<script>` tags already in `<head>`. Use `escapeHtml`/`.text()` for user inputs to prevent XSS.
   - **Status**: `- [x]`

2. **Step 2: Verify Django MVC routing**
   - **Files to inspect (no edit expected unless missing)**: `adk_bug_ticket_agent/views.py`, `adk_bug_ticket_agent/urls.py`, `web/urls.py`
   - **Changes needed**: Confirm `GET` renders `adk_agent/interact.html` on `/`, `/agent/`, `/agent/interact/`, and `/agent/chat/`, and `POST` validates the OpenAPI payload.
   - **Status**: `- [x]`

3. **Step 3: Add automated tests for OPS-11 UI & routing**
   - **Files to create**: `tests/test_ops11_ui.py`
   - **Changes needed**:
     - Test `GET` on `/`, `/agent/`, `/agent/interact/`, and `/agent/chat/` returns HTTP `200`, `text/html`, and includes expected UI elements (`IT Bug Assistant`, `message-input`, `send-button`, `theme-toggle-btn`, `jquery-3.7.1`, `/agent/interact/`).
     - Test `POST /agent/interact/` with invalid JSON and missing required fields returns HTTP `400`.
     - Test `PUT /agent/interact/` returns HTTP `405`.
   - **Implementation Notes**: Use Django's `Client` with `DJANGO_SETTINGS_MODULE=web.settings` (or `pytest` fixture using `django.test.Client`).
   - **Status**: `- [x]`

4. **Step 4: Run tests, start server, and execute `curl` sanity checks**
   - **Files to modify**: None
   - **Changes needed**:
     - Run `uv run pytest tests/test_ops11_ui.py`.
     - Start Django dev server (`uv run python manage.py runserver 0.0.0.0:8000` or backgrounded during sanity check) and run `curl` checks against `/`, `/agent/`, `/agent/interact/`, `/agent/chat/`, plus a malformed `POST /agent/interact/` returning `400` and `PUT /agent/interact/` returning `405`.
   - **Status**: `- [ ]`

## 🧪 Verification & Testing Strategy
- **Unit/Integration Tests**: `tests/test_ops11_ui.py` verifying HTTP status codes, rendered HTML structure, jQuery/Marked.js presence, dark mode hooks, and `POST`/`PUT` contract validation.
- **Commands**:
  - `uv run pytest tests/test_ops11_ui.py`
  - `curl -sS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/`
  - `curl -sS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/agent/`
  - `curl -sS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/agent/interact/`
  - `curl -sS -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/agent/chat/`
  - `curl -sS -X POST -H "Content-Type: application/json" -d '{}' -w "\n%{http_code}\n" http://127.0.0.1:8000/agent/interact/`
  - `curl -sS -X PUT -w "\n%{http_code}\n" http://127.0.0.1:8000/agent/interact/`
- **Expected Results**:
  - All `GET` routes return `200` with complete HTML containing the chat UI and dark mode toggle.
  - Empty `POST /agent/interact/` returns `400` with `{"error": "Invalid payload structure."}`.
  - `PUT /agent/interact/` returns `405` with `{"error": "Unsupported method"}`.
  - `uv run pytest tests/test_ops11_ui.py` exits `0`.

## 🎯 Success Criteria
1. `adk_bug_ticket_agent/templates/adk_agent/interact.html` is a complete, valid HTML5 document with a modern responsive chat UI, light/dark mode toggle persisted in `localStorage`, and FOUC prevention.
2. Submitting a message via the UI (or `Enter`) uses jQuery `$.ajax` to send the exact `openapi.yaml` payload to `POST /agent/interact/` and renders assistant Markdown responses and error states cleanly.
3. All MVC routes (`/`, `/agent/`, `/agent/interact/`, `/agent/chat/`) serve the updated template with HTTP `200`.
4. Automated tests in `tests/test_ops11_ui.py` pass and `curl` sanity checks confirm expected status codes on all new and existing URIs.
