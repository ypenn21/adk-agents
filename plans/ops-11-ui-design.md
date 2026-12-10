# Feature Implementation Plan: OPS-11 Create UI

## 📋 Todo Checklist
- [x] Task 1: Complete `adk_bug_ticket_agent/templates/adk_agent/interact.html` with modern responsive CSS (light & dark mode) and FOUC-free theme initialization
- [x] Task 2: Implement chat UI layout (header with dark mode toggle & new-chat button, scrollable message area, typing indicator, input form with send button)
- [x] Task 3: Implement jQuery chat client in `interact.html` targeting `POST /agent/interact/` per `openapi.yaml` (session management, Markdown rendering via `marked.js`, error/timeout handling)
- [x] Task 4: Add automated Django view tests in `tests/test_views.py` covering `GET` and `POST` on `/agent/`, `/agent/interact/`, and `/agent/chat/`
- [x] Task 5: Run `pytest` and perform live server + `curl` sanity checks on all URIs

## 🔍 Analysis & Investigation

### Codebase Structure
- `adk_bug_ticket_agent/templates/adk_agent/interact.html`: Currently a 41-line incomplete HTML stub containing `<head>` with Google Fonts (`Inter`), jQuery 3.7.1 CDN, `marked.js` CDN, and an unclosed `<header>` element.
- `adk_bug_ticket_agent/views.py`: Contains `interact_with_agent(request)` (async Django view, `@csrf_exempt`), which handles `POST` requests with JSON payload matching `openapi.yaml` and `GET` requests by rendering `'adk_agent/interact.html'`.
- `adk_bug_ticket_agent/urls.py`: Maps `""` (`interact_root`), `"interact/"` (`interact_with_agent`), and `"chat/"` (`chat`) to `views.interact_with_agent`.
- `openapi.yaml`: Defines `GET /agent/interact/` (returns `text/html`) and `POST /agent/interact/` (accepts `appName`, `userId`, `sessionId`, `newMessage`, `streaming`; returns `content.parts[0].text`, `content.role`, `timestamp`).
- `tests/`: Currently has no `test_views.py`; `pyproject.toml` configures `pytest` with `pythonpath = ["."]` and `testpaths = ["tests"]`.

### Current Architecture
- **Django MVT Layer**: `web_ui/urls.py` routes `/agent/` to `adk_bug_ticket_agent.urls`. `views.interact_with_agent` serves the HTML template on `GET` and acts as the JSON API endpoint on `POST`.
- **ADK Agent Layer**: `views.interact_with_agent` lazy-loads `_service_manager.session_service`, `_service_manager.root_agent`, and `_service_manager.memory_service` from `adk_bug_ticket_agent/agent.py` and executes `Runner.run_async(...)` with a configurable `AGENT_INTERACTION_TIMEOUT` (default 110s).
- **Frontend Layer**: Single-page HTML/CSS/jQuery template served directly by Django, using `marked.js` for rendering Markdown responses from the agent.

### Dependencies & Integration Points
- **jQuery 3.7.1** (`https://code.jquery.com/jquery-3.7.1.min.js`): Already included in `interact.html` for DOM manipulation and `$.ajax()` calls.
- **Marked.js** (`https://cdn.jsdelivr.net/npm/marked/marked.min.js`): Already included in `interact.html` for Markdown-to-HTML rendering of agent responses.
- **Google Fonts (`Inter`)**: Already included in `interact.html`.
- **OpenAPI Contract (`openapi.yaml`)**: `POST /agent/interact/` request and response schemas.

### Considerations & Challenges
- **XSS / HTML Sanitization**: User messages must be inserted using `.text()` (never `.html()`) to prevent XSS. Agent responses rendered via `marked.parse()` should be rendered into a dedicated `.message-bubble` container.
- **Dark Mode FOUC Prevention**: The `<script>` in `<head>` must synchronously read `localStorage.getItem('theme')` (or `window.matchMedia('(prefers-color-scheme: dark)')`) and set `document.documentElement.setAttribute('data-theme', theme)` before first paint.
- **Session Persistence**: Client-side `sessionId` and `userId` should be generated/persisted in `localStorage` so multi-turn conversations maintain context across page reloads, with a "New Chat" button to rotate `sessionId`.
- **Timeout Handling**: Backend `AGENT_INTERACTION_TIMEOUT` defaults to 110s (returning HTTP 504 on timeout). The jQuery `$.ajax` timeout should be set to `120000` ms (120s) so the client does not abort prematurely.
- **ADK / Django Separation**: No changes to `adk_bug_ticket_agent/agent.py` or `tools/` are needed; all changes are confined to the Django template and tests.

### Resolved Design Decisions
None — all paths were clear from requirements and codebase exploration.

## 📐 Technical Specification & Design

### Component Architecture
1. **Theme Controller (Inline `<head>` script + Header Toggle)**:
   - Reads/writes `localStorage.getItem('theme')` (`'light'` | `'dark'`).
   - Sets `data-theme` attribute on `<html>` element.
   - CSS custom properties (`--bg-primary`, `--bg-secondary`, `--text-primary`, `--border-color`, `--accent`, etc.) defined under `:root` and `[data-theme="dark"]`.
2. **Chat UI Layout (`<body>`)**:
   - `<header>`: Brand icon + "IT Bug Assistant" title + Online status pill + "New Chat" button + Dark Mode toggle button.
   - `<main class="chat-container">`: Scrollable `#chat-messages` area with an initial welcome message and empty-state/message bubbles (`.message.user`, `.message.assistant`), plus a `#typing-indicator` element.
   - `<footer class="chat-input-area">`: `<form id="chat-form">` containing `<textarea id="message-input">` (supports `Enter` to send, `Shift+Enter` for newline) and `<button id="send-button" type="submit">`.
3. **jQuery Chat Client (`<script>` at end of `<body>`)**:
   - Manages `appName` (`"AgentBugAssistant"`), `userId`, and `sessionId` in `localStorage`.
   - Sends `POST /agent/interact/` via `$.ajax` with `contentType: 'application/json'` and `timeout: 120000`.
   - Disables input/button and shows `#typing-indicator` while request is in flight; re-enables on completion.
   - Appends user message immediately, and appends assistant response (parsed with `marked.parse()`) or error banner on failure.

### Mermaid Diagram
```mermaid
sequenceDiagram
    participant U as User Browser (jQuery)
    participant D as Django View (interact_with_agent)
    participant A as ADK Runner & Agent

    U->>D: GET /agent/interact/
    D-->>U: 200 OK (adk_agent/interact.html)
    U->>U: Init theme (localStorage) & sessionId
    U->>D: POST /agent/interact/ (JSON per openapi.yaml)
    D->>A: runner.run_async(user_id, session_id, new_message)
    A-->>D: Final response event
    D-->>U: 200 OK {"content": {"parts": [{"text": "..."}], "role": "model"}, "timestamp": ...}
    U->>U: Render Markdown via marked.js & scroll to bottom
```

### Schemas & Models
No database schema or Django model changes required. Request/response payloads strictly follow `openapi.yaml`:
- **Request**:
  ```json
  {
    "appName": "AgentBugAssistant",
    "userId": "<string>",
    "sessionId": "<string>",
    "newMessage": {
      "role": "user",
      "parts": [{"text": "<string>"}]
    },
    "streaming": false
  }
  ```
- **Response (200)**:
  ```json
  {
    "content": {
      "parts": [{"text": "<string>"}],
      "role": "model"
    },
    "timestamp": 1700000000.0
  }
  ```

### API & Code Signatures
- Existing view: `async def interact_with_agent(request)` in `adk_bug_ticket_agent/views.py` (no signature changes needed).
- Existing URLs: `""`, `"interact/"`, `"chat/"` in `adk_bug_ticket_agent/urls.py` (no changes needed).

## 📝 Step-by-Step Implementation Steps

1. **Step 1: Complete `interact.html` with CSS, Dark Mode, and Chat Layout**
   - **Files to modify/create**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Add FOUC-prevention script in `<head>` to set `data-theme` from `localStorage` or `prefers-color-scheme`.
     - Add `<style>` block with CSS variables for `[data-theme="light"]` and `[data-theme="dark"]`, responsive flexbox layout (`100dvh`), styled header, message bubbles, code blocks, typing indicator animation, and input bar.
     - Close `<header>` properly, adding `#new-chat-btn` and `#theme-toggle` buttons.
     - Add `<main id="chat-messages">` with initial assistant greeting and `#typing-indicator`.
     - Add `<footer>` with `<form id="chat-form">`, `<textarea id="message-input">`, and `<button id="send-button">`.
   - **Implementation Notes**: Keep all CSS self-contained in `<style>` so no extra static file collection is required.
   - **Status**: `- [x]`

2. **Step 2: Implement jQuery Chat & Theme Logic in `interact.html`**
   - **Files to modify/create**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Add `$(document).ready(function () { ... })` block.
     - Implement theme toggle click handler updating `data-theme` and `localStorage`.
     - Implement `getOrCreateId(key, prefix)` for `userId` and `sessionId`, plus `#new-chat-btn` handler to reset `sessionId` and clear `#chat-messages`.
     - Implement `appendMessage(role, text)` using `.text()` for user messages and `marked.parse(text)` for assistant messages, then auto-scroll.
     - Implement `#chat-form` submit handler and `Enter` keydown handler on `#message-input` to send `POST /agent/interact/` via `$.ajax`.
   - **Implementation Notes**: Handle `jqXHR.responseJSON?.error` gracefully for 400/500/504 responses.
   - **Status**: `- [x]`

3. **Step 3: Add Automated Django View Tests**
   - **Files to modify/create**: `tests/test_views.py`
   - **Changes needed**:
     - Test `GET /agent/`, `GET /agent/interact/`, and `GET /agent/chat/` return HTTP 200 and contain expected HTML elements (`#chat-form`, `#message-input`, `#send-button`, `data-theme`).
     - Test `POST /agent/interact/` with invalid JSON (400), missing fields (400), and unsupported HTTP method `PUT` (405).
   - **Implementation Notes**: Use Django's `AsyncClient` or `Client` with `pytest-django` / `django.test.AsyncClient`.
   - **Status**: `- [x]`

## 🧪 Verification & Testing Strategy
- **Unit/Integration Tests**:
  - Run `uv run pytest tests/test_views.py` to verify all `GET`, `POST`, and error-handling paths.
- **Commands**:
  - `uv run pytest tests/test_views.py`
  - Start local server: `uv run python manage.py runserver 0.0.0.0:8000`
  - Sanity `curl` checks:
    - `curl -i http://127.0.0.1:8000/agent/`
    - `curl -i http://127.0.0.1:8000/agent/interact/`
    - `curl -i http://127.0.0.1:8000/agent/chat/`
    - `curl -s -X POST http://127.0.0.1:8000/agent/interact/ -H "Content-Type: application/json" -d '{"appName":"AgentBugAssistant","userId":"curl_user","sessionId":"curl_session","newMessage":{"role":"user","parts":[{"text":"Hello"}]}}'`
- **Expected Results**:
  - All `pytest` tests pass.
  - `GET` requests return HTTP 200 with complete HTML.
  - `POST` request returns HTTP 200 JSON (or expected 500/504 if external API keys/MCP toolbox are not running locally, confirming the endpoint is wired).

## 🎯 Success Criteria
1. `adk_bug_ticket_agent/templates/adk_agent/interact.html` is valid, complete HTML5 with modern light/dark mode styling, a chat input box, and a send button powered by jQuery.
2. Submitting a message sends a `POST /agent/interact/` request matching `openapi.yaml` and renders the assistant's Markdown response.
3. `GET` requests to `/agent/`, `/agent/interact/`, and `/agent/chat/` all serve the updated template with HTTP 200.
4. Automated tests in `tests/test_views.py` pass via `uv run pytest`.
