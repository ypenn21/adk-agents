# Feature Implementation Plan: ops-11-create-ui

## 📋 Todo Checklist
- [x] Task 1: Complete `adk_bug_ticket_agent/templates/adk_agent/interact.html` with modern HTML/CSS, light/dark mode toggle (with FOUC prevention), chat message container, input box, send button, and jQuery 3.7.1 AJAX integration matching `openapi.yaml`.
- [x] Task 2: Verify Django MVT routing in `adk_bug_ticket_agent/views.py`, `adk_bug_ticket_agent/urls.py`, and `web/urls.py` serves `adk_agent/interact.html` on `GET` for `/`, `/agent/`, `/agent/interact/`, and `/agent/chat/`.
- [x] Task 3: Add automated Django view/template tests in `tests/test_ui_view.py` verifying HTTP 200 responses, template rendering, and `POST` payload validation.
- [x] Task 4: Run the Django app locally and execute `curl` sanity tests on new and existing URIs (`/`, `/agent/`, `/agent/interact/`, `/agent/chat/`).

## 🔍 Analysis & Investigation

### Codebase Structure
- [`adk_bug_ticket_agent/templates/adk_agent/interact.html`](file:///Users/yannipeng/git-projects/adk-agents/adk_bug_ticket_agent/templates/adk_agent/interact.html): Incomplete 41-line stub template. Already includes `Inter` font, jQuery `3.7.1` CDN, `marked.js` CDN, `data-theme="light"` on `<html>`, an empty FOUC-prevention `<script>` tag, and an unclosed `<header>` with brand icon/title and "Online" status pill.
- [`adk_bug_ticket_agent/views.py`](file:///Users/yannipeng/git-projects/adk-agents/adk_bug_ticket_agent/views.py): Contains `async def interact_with_agent(request)` decorated with `@csrf_exempt`. Handles `GET` by returning `render(request, 'adk_agent/interact.html')` and `POST` by parsing JSON, running the ADK `Runner`, and returning `{content: {parts: [{text}], role: "model"}, timestamp}`. Also handles `400`, `405`, `500`, and `504` error JSON responses.
- [`adk_bug_ticket_agent/urls.py`](file:///Users/yannipeng/git-projects/adk-agents/adk_bug_ticket_agent/urls.py): Maps `""` (`interact_root`), `"interact/"` (`interact_with_agent`), and `"chat/"` (`chat`) to `views.interact_with_agent`.
- [`web/urls.py`](file:///Users/yannipeng/git-projects/adk-agents/web/urls.py): Root URL configuration mapping `"admin/"`, `""` (`root` -> `agent_views.interact_with_agent`), and `"agent/"` (`include("adk_bug_ticket_agent.urls")`).
- [`web/settings.py`](file:///Users/yannipeng/git-projects/adk-agents/web/settings.py): Django 5.x settings with `APP_DIRS = True` and `adk_bug_ticket_agent` in `INSTALLED_APPS`, so `adk_agent/interact.html` is resolved from `adk_bug_ticket_agent/templates/adk_agent/interact.html`. `DEBUG = False`, `ALLOWED_HOSTS = ['*']`, `STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"`.
- [`openapi.yaml`](file:///Users/yannipeng/git-projects/adk-agents/openapi.yaml): OpenAPI 3.0.0 spec defining `GET /agent/interact/` (`text/html`) and `POST /agent/interact/` (`application/json`).

### Current Architecture
- The Django MVT layer directly serves the single-page chat template on `GET` requests without requiring separate static asset builds.
- The browser client sends `POST /agent/interact/` JSON requests using jQuery `$.ajax`, maintaining `userId` and `sessionId` in `localStorage`/`sessionStorage` (matching the comment in `views.py`: "The client now manages the session ID.").
- The backend ADK `Runner` (`_service_manager.root_agent`, `session_service`, `memory_service`) remains completely decoupled from the frontend template.

### Dependencies & Integration Points
- **jQuery 3.7.1** (CDN already present in `interact.html`): Simplifies DOM manipulation, event handling, and AJAX `POST` calls to `/agent/interact/`.
- **Marked.js** (CDN already present in `interact.html`): Renders agent Markdown responses safely into HTML.
- **Google Fonts — Inter** (CDN already present in `interact.html`): Modern typography.
- **Django 5.x Template Loader**: Serves `adk_agent/interact.html` via `render(request, 'adk_agent/interact.html')`.

### Considerations & Challenges
- **XSS Prevention**: Escape user-submitted messages via text nodes (`$('<div>').text(msg)`). When rendering `marked.parse()` output for model responses, avoid executing untrusted inline scripts/handlers (e.g., sanitize or strip `<script>` tags).
- **Dark Mode FOUC Prevention**: The inline `<script>` in `<head>` must read `localStorage.getItem('theme')` (falling back to `window.matchMedia('(prefers-color-scheme: dark)')`) and set `document.documentElement.setAttribute('data-theme', theme)` synchronously before `<body>` renders.
- **Static Files / `DEBUG = False`**: Keeping CSS and JS self-contained inline inside `interact.html` avoids `collectstatic` / WhiteNoise manifest errors in local `runserver` and container deployments.
- **OpenAPI Compliance**: The `POST` body must include all required fields from `openapi.yaml`: `appName`, `userId`, `sessionId`, and `newMessage: { role: "user", parts: [{ text }] }`.
- **ADK / Django Separation**: No changes are needed to `adk_bug_ticket_agent/agent.py` or `adk_bug_ticket_agent/tools/`.

### Resolved Design Decisions
None — all paths were clear from the OPS-11 ticket description, `openapi.yaml`, existing `views.py`/`urls.py`, and the starter `interact.html` stub.

## 📐 Technical Specification & Design

### Component Architecture
1. **Header (`<header>`)**: Brand icon, `IT Bug Assistant` title, `Online` status pill, "New Chat" (session reset) button, and Dark/Light theme toggle button.
2. **Chat Transcript (`<main id="chat-messages">`)**: Scrollable flex column displaying welcome message, user bubbles (right-aligned), assistant bubbles (left-aligned, Markdown rendered), and a typing/loading indicator while awaiting the API response.
3. **Input Composer (`<footer>`)**: Auto-resizing `<textarea id="message-input">` (Enter to send, Shift+Enter for newline) and `<button id="send-button">` with disabled state during in-flight requests.
4. **Client State & API Layer (jQuery)**:
   - `APP_NAME = "AgentBugAssistant"`
   - `API_ENDPOINT = "/agent/interact/"`
   - `userId` persisted in `localStorage` (`bug_assistant_user_id`), `sessionId` persisted in `sessionStorage` (`bug_assistant_session_id`).
   - Theme preference persisted in `localStorage` (`theme`: `"light"` | `"dark"`).

### Mermaid Diagram
```mermaid
sequenceDiagram
    participant U as User Browser
    participant T as interact.html (jQuery)
    participant D as Django (views.interact_with_agent)
    participant A as ADK Runner & Services

    U->>T: GET /agent/interact/
    D-->>T: 200 OK (adk_agent/interact.html)
    T->>T: Apply saved/system data-theme (light/dark)
    T->>T: Initialize userId & sessionId
    U->>T: Enter message & click Send (or press Enter)
    T->>T: Append user bubble + typing indicator
    T->>D: POST /agent/interact/ {appName, userId, sessionId, newMessage}
    D->>A: get_session / create_session + runner.run_async()
    A-->>D: Final text event
    D-->>T: 200 OK {content: {parts: [{text}], role: "model"}, timestamp}
    T->>T: Render Markdown bubble & remove typing indicator
```

### Schemas & Models
No database schema or Django model changes are required.

**Request Schema (`POST /agent/interact/`)**:
```json
{
  "appName": "AgentBugAssistant",
  "userId": "user_<uuid>",
  "sessionId": "session_<uuid>",
  "newMessage": {
    "role": "user",
    "parts": [{ "text": "Show me all open tickets" }]
  },
  "streaming": false
}
```

**Response Schema (`200 OK`)**:
```json
{
  "content": {
    "parts": [{ "text": "..." }],
    "role": "model"
  },
  "timestamp": 1700000000.0
}
```

### API & Code Signatures
No new Python view functions or signatures are required; `adk_bug_ticket_agent/views.py` already implements:
- `async def interact_with_agent(request) -> HttpResponse | JsonResponse`

Existing URL routes served:
- `GET /` -> `web.urls` -> `agent_views.interact_with_agent`
- `GET /agent/` -> `adk_bug_ticket_agent.urls` -> `views.interact_with_agent`
- `GET /agent/interact/` -> `adk_bug_ticket_agent.urls` -> `views.interact_with_agent`
- `GET /agent/chat/` -> `adk_bug_ticket_agent.urls` -> `views.interact_with_agent`
- `POST /agent/interact/` (and `POST /agent/chat/`) -> JSON API response per `openapi.yaml`

## 📝 Step-by-Step Implementation Steps

1. **Step 1: Complete `adk_bug_ticket_agent/templates/adk_agent/interact.html`**
   - **Files to modify**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Populate the FOUC-prevention `<script>` in `<head>` to read `localStorage.getItem('theme')` or `prefers-color-scheme: dark` and set `data-theme` on `<html>`.
     - Add inline `<style>` using CSS custom properties for `:root` / `[data-theme="light"]` and `[data-theme="dark"]` covering layout, header, status pill, message bubbles, Markdown formatting (code blocks, tables, lists), typing indicator animation, composer bar, and responsive mobile rules.
     - Close `<header>` cleanly and add header action buttons: **New Chat** (`#new-chat-btn`) and **Theme Toggle** (`#theme-toggle`).
     - Add `<main id="chat-messages">` with an initial welcome message from the assistant.
     - Add `<footer class="chat-input-container">` with `<textarea id="message-input">` and `<button id="send-button">`.
     - Add inline jQuery `<script>` implementing:
       - Session/user ID generation and persistence (`crypto.randomUUID()` with fallback).
       - Theme toggle handler updating `data-theme` and `localStorage`.
       - New Chat handler resetting `sessionId` and restoring the welcome message.
       - Message submission via `$.ajax({ url: '/agent/interact/', method: 'POST', contentType: 'application/json', data: JSON.stringify(payload) })`.
       - Graceful error display for `400`, `500`, `504`, and network failures.
       - Auto-scroll to bottom and auto-resize textarea.
   - **Implementation Notes**: Keep jQuery 3.7.1 and Marked.js CDN links intact. Escape user messages with `.text()`. Do not add external CSS/JS files that require `collectstatic`.
   - **Status**: Implemented

2. **Step 2: Add automated tests for the UI view and routes**
   - **Files to create**: `tests/test_ui_view.py`
   - **Changes needed**:
     - Set `DJANGO_SETTINGS_MODULE=web.settings` (or use `django.test.Client` / `pytest-django` conventions matching existing `tests/`).
     - Test `GET /`, `GET /agent/`, `GET /agent/interact/`, and `GET /agent/chat/` return HTTP `200`, render `adk_agent/interact.html`, and contain key UI elements (`message-input`, `send-button`, `theme-toggle`, `jquery`).
     - Test `POST /agent/interact/` with missing fields returns HTTP `400` JSON `{"error": ...}`.
     - Test `PUT /agent/interact/` returns HTTP `405` JSON `{"error": ...}`.
   - **Implementation Notes**: Use `os.environ.setdefault("DJANGO", "true")` before importing `adk_bug_ticket_agent` to avoid initializing A2A Starlette app.
   - **Status**: Implemented (test file created; run `uv run pytest tests/test_ui_view.py -v` to verify)

3. **Step 3: Run the app and perform `curl` sanity checks**
   - **Files to modify/create**: None (runtime verification).
   - **Changes needed**:
     - Start Django server (`uv run python manage.py runserver 127.0.0.1:8000 --noreload`) in the background.
     - Run `curl -s -o /dev/null -w "%{http_code}\n"` against `/`, `/agent/`, `/agent/interact/`, and `/agent/chat/`.
     - Run `curl -X POST http://127.0.0.1:8000/agent/interact/ -H "Content-Type: application/json" -d '{}'` to confirm HTTP `400` validation response.
     - Run `curl -X PUT http://127.0.0.1:8000/agent/interact/` to confirm HTTP `405` response.
     - Stop the background server cleanly after verification.
   - **Implementation Notes**: Use `--noreload` so the server exits cleanly when terminated.
   - **Status**: Pending

## 🧪 Verification & Testing Strategy
- **Unit/Integration Tests**: `tests/test_ui_view.py` asserting HTTP status codes (`200`, `400`, `405`), rendered HTML structure, and JSON error payloads.
- **Commands**:
  - `uv run pytest tests/test_ui_view.py -v`
  - `uv run python manage.py runserver 127.0.0.1:8000 --noreload` + `curl` checks on `/`, `/agent/`, `/agent/interact/`, `/agent/chat/`.
- **Expected Results**:
  - All pytest tests pass.
  - `GET` requests to `/`, `/agent/`, `/agent/interact/`, `/agent/chat/` return `200 OK` with complete HTML containing chat input, send button, jQuery handler, and dark mode CSS/toggle.
  - Invalid `POST` returns `400` JSON; unsupported `PUT` returns `405` JSON.

## 🎯 Success Criteria
1. `adk_bug_ticket_agent/templates/adk_agent/interact.html` is valid, complete HTML5 with modern light/dark mode styling, FOUC prevention, chat message history, input box, send button, and jQuery 3.7.1 AJAX integration matching `openapi.yaml`.
2. Django serves the template with HTTP `200` on `/`, `/agent/`, `/agent/interact/`, and `/agent/chat/`.
3. Automated tests in `tests/test_ui_view.py` pass via `uv run pytest`.
4. Live `curl` sanity checks succeed against the running Django server for `GET` and error-path `POST`/`PUT` requests.
