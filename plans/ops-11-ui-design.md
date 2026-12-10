# Feature Implementation Plan: OPS-11 Create UI

## 📋 Todo Checklist
- [x] Task 1: Complete `adk_bug_ticket_agent/templates/adk_agent/interact.html` with modern CSS (light/dark mode via CSS custom properties and `data-theme`), responsive chat layout, message bubbles, typing indicator, and input bar with Send button.
- [x] Task 2: Implement jQuery-based JavaScript in `adk_bug_ticket_agent/templates/adk_agent/interact.html` to manage `sessionId`/`userId` in `localStorage`, toggle light/dark theme without FOUC, send `POST` requests to `/agent/interact/` matching `openapi.yaml`, render Markdown responses via `marked.js`, and handle loading/error states.
- [x] Task 3: Verify Django URL routing (`adk_bug_ticket_agent/urls.py`) and view (`adk_bug_ticket_agent/views.py`) serve `adk_agent/interact.html` on `GET` and handle `POST` JSON payloads.
- [x] Task 4: Add automated Django `TestCase` / `pytest` tests verifying `GET /agent/interact/`, `GET /agent/chat/`, and `POST /agent/interact/` contract.
- [ ] Task 5: Run the Django app locally and execute `curl` sanity tests on new and existing URIs (`/agent/`, `/agent/interact/`, `/agent/chat/`).

---

## 🔍 Analysis & Investigation

### Codebase Structure
- `adk_bug_ticket_agent/templates/adk_agent/interact.html`: Currently a 41-line incomplete HTML skeleton containing `<html lang="en" data-theme="light">`, empty FOUC-prevention `<script>`, Google Fonts (`Inter`), jQuery 3.7.1 CDN, Marked.js CDN, and a partial `<header>` with `.header-brand`. Missing CSS styles, theme toggle button, chat message container, input form, and jQuery interaction script.
- `adk_bug_ticket_agent/views.py`: Contains `async def interact_with_agent(request)` (lines 18–122). On `GET`, it executes `return render(request, 'adk_agent/interact.html')`. On `POST`, it parses JSON (`appName`, `userId`, `sessionId`, `newMessage`), invokes ADK `Runner.run_async`, and returns `JsonResponse({"content": {"parts": [{"text": ...}], "role": "model"}, "timestamp": ...})`.
- `adk_bug_ticket_agent/urls.py`: Maps `""` (`interact_root`), `"interact/"` (`interact_with_agent`), and `"chat/"` (`chat`) to `views.interact_with_agent`.
- `openapi.yaml`: Defines the `/agent/interact/` `GET` and `POST` contract, including required request fields (`appName`, `userId`, `sessionId`, `newMessage.parts[0].text`) and response schema (`content.parts[0].text`, `content.role`, `timestamp`).

### Current Architecture
- **Django MVT**: `views.interact_with_agent` serves both the HTML template (`GET`) and the JSON API (`POST`).
- **Frontend**: Self-contained single-file Django template (`interact.html`) using jQuery 3.7.1 for DOM manipulation/AJAX and `marked.js` for rendering Markdown from the agent's response.
- **Session Management**: `views.py` expects the client to supply `appName`, `userId`, and `sessionId` in each `POST` request so ADK `session_service` can maintain conversation history across turns.

### Dependencies & Integration Points
- **jQuery 3.7.1** (`https://code.jquery.com/jquery-3.7.1.min.js`): Used for event handling, DOM updates, and `$.ajax` calls.
- **Marked.js** (`https://cdn.jsdelivr.net/npm/marked/marked.min.js`): Used to parse Markdown in agent responses into HTML.
- **Google Fonts (`Inter`)**: Typography.
- **Backend Endpoint**: `POST /agent/interact/` (and `/agent/chat/`).

### Considerations & Challenges
- **XSS Prevention**: When rendering user messages, always use `.text()` in jQuery rather than `.html()`. For agent Markdown responses rendered via `marked.parse()`, sanitize or configure `marked` safely and escape raw HTML if needed.
- **FOUC (Flash of Unstyled Content)**: The inline `<script>` in `<head>` must read `localStorage.getItem('theme')` (or `window.matchMedia('(prefers-color-scheme: dark)')`) and set `document.documentElement.setAttribute('data-theme', ...)` before `<body>` renders.
- **Timeout Handling**: `views.py` has `AGENT_INTERACTION_TIMEOUT = 110` seconds and returns HTTP `504` on timeout. The frontend `$.ajax` timeout should be >= 115,000 ms (or omitted/handled gracefully) and disable the Send button while a request is in flight.
- **CSRF**: `interact_with_agent` is decorated with `@csrf_exempt`, so `$.ajax` `POST` with `contentType: 'application/json'` works directly.

### Resolved Design Decisions
None — all paths were clear from requirements and codebase exploration.

---

## 📐 Technical Specification & Design

### Component Architecture
The UI is implemented in `adk_bug_ticket_agent/templates/adk_agent/interact.html` as a self-contained responsive web application with four logical layers:
1. **Theme & Layout Layer (CSS)**: CSS custom properties under `:root` (`data-theme="light"`) and `[data-theme="dark"]` for background, surface, text, border, user-bubble, and agent-bubble colors. Flexbox full-viewport layout (`100dvh`) with sticky header, scrollable `#chat-messages` area, and sticky `#chat-form` footer.
2. **Header Component**: Brand icon, title (`IT Bug Assistant`), online status pill, New Chat button (resets `sessionId`), and Dark/Light mode toggle button.
3. **Chat Stream Component**: Displays welcome message, user messages (right-aligned), agent messages (left-aligned, Markdown-rendered), and an animated typing indicator while awaiting the API response.
4. **Input & API Client (jQuery)**: Captures `Enter` (without `Shift`) or Send button click, validates non-empty input, appends user bubble, sends `$.ajax` `POST` to `/agent/interact/`, and renders the agent response or error banner.

### Mermaid Diagram
```mermaid
sequenceDiagram
    participant U as User Browser (jQuery)
    participant D as Django View (interact_with_agent)
    participant A as ADK Runner & Agent

    U->>D: GET /agent/interact/
    D-->>U: 200 OK (interact.html)
    Note over U: Init theme from localStorage<br/>Init userId & sessionId
    U->>U: User types message & clicks Send
    U->>D: POST /agent/interact/ {appName, userId, sessionId, newMessage}
    D->>A: runner.run_async(user_id, session_id, new_message)
    A-->>D: Final response event
    D-->>U: 200 OK {content: {parts: [{text}], role: "model"}, timestamp}
    U->>U: Render Markdown via marked.parse()
```

### Schemas & Models
No database schema changes are required. The `POST /agent/interact/` payload must strictly match `openapi.yaml`:
```json
{
  "appName": "AgentBugAssistant",
  "userId": "<persisted-in-localStorage>",
  "sessionId": "<persisted-in-localStorage>",
  "newMessage": {
    "role": "user",
    "parts": [{ "text": "<user-input>" }]
  },
  "streaming": false
}
```

### API & Code Signatures
- **Existing Django View** (`adk_bug_ticket_agent/views.py`):
  `async def interact_with_agent(request)` — no signature changes needed; already renders `'adk_agent/interact.html'` on `GET`.
- **Frontend JS Functions** (inside `interact.html` `<script>`):
  - `getOrCreateId(storageKey, prefix)`: Returns or generates a persistent ID in `localStorage`.
  - `toggleTheme()`: Switches `data-theme` between `'light'` and `'dark'` and persists to `localStorage`.
  - `appendMessage(role, text)`: Appends a styled message bubble (`.text()` for user, `marked.parse()` for model) and scrolls `#chat-messages` to bottom.
  - `sendMessage(text)`: Disables input, shows typing indicator, executes `$.ajax` `POST` to `/agent/interact/`, and handles `200` / error responses.

---

## 📝 Step-by-Step Implementation Steps

1. **Step 1: Add FOUC-prevention script and complete CSS in `interact.html`**
   - **Files to modify**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Populate the `<head>` inline `<script>` to read `localStorage.getItem('theme')` or `prefers-color-scheme: dark` and set `document.documentElement.setAttribute('data-theme', theme)`.
     - Add `<style>` block defining `:root` (light) and `[data-theme="dark"]` CSS variables, flexbox layout (`body { display: flex; flex-direction: column; height: 100dvh; }`), header controls, message bubbles, typing indicator animation, and responsive input bar.
   - **Status**: `- [x]`

2. **Step 2: Complete HTML body structure in `interact.html`**
   - **Files to modify**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Close `<header>` properly after adding header action buttons (`#new-chat-btn` and `#theme-toggle-btn`).
     - Add `<main id="chat-messages">` with an initial welcome message from the assistant.
     - Add `<footer>` with `<form id="chat-form">`, `<textarea id="message-input">`, and `<button type="submit" id="send-btn">Send</button>`.
   - **Status**: `- [x]`

3. **Step 3: Implement jQuery chat & theme logic in `interact.html`**
   - **Files to modify**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Inside `$(document).ready(function() { ... })`, wire `#theme-toggle-btn`, `#new-chat-btn`, `#chat-form` submit, and `Enter` key handling on `#message-input`.
     - Implement `$.ajax({ url: '/agent/interact/', method: 'POST', contentType: 'application/json', data: JSON.stringify(payload), timeout: 115000 })`.
     - Extract `response.content.parts[0].text` on success, or display `xhr.responseJSON?.error` on failure.
   - **Status**: `- [x]`

4. **Step 4: Add automated tests**
   - **Files to create/modify**: `tests/test_ui_views.py` (or `adk_bug_ticket_agent/tests.py`)
   - **Changes needed**:
     - Test `GET /agent/interact/` returns `200` and contains `IT Bug Assistant`, `jquery-3.7.1.min.js`, `#chat-form`, `#message-input`, `#send-btn`, and `data-theme`.
     - Test `GET /agent/chat/` and `GET /agent/` return `200`.
     - Test `POST /agent/interact/` with invalid JSON returns `400`.
   - **Status**: `- [x]`

---

## 🧪 Verification & Testing Strategy
- **Unit/Integration Tests**:
  Run Django tests:
  ```bash
  uv run python manage.py test
  ```
- **Live Server & `curl` Sanity Tests**:
  Start the Django development server:
  ```bash
  uv run python manage.py runserver 8000
  ```
  Run `curl` sanity checks on existing and new URIs:
  ```bash
  curl -i http://127.0.0.1:8000/agent/
  curl -i http://127.0.0.1:8000/agent/interact/
  curl -i http://127.0.0.1:8000/agent/chat/
  curl -i -X POST http://127.0.0.1:8000/agent/interact/ \
    -H "Content-Type: application/json" \
    -d '{"appName":"AgentBugAssistant","userId":"curl_user","sessionId":"curl_sess_1","newMessage":{"role":"user","parts":[{"text":"Hello"}]},"streaming":false}'
  ```
- **Expected Results**:
  - `GET` requests return HTTP `200 OK` with the rendered HTML containing the chat UI, jQuery, and dark mode support.
  - `POST` request returns HTTP `200 OK` with JSON matching `openapi.yaml` (`content.parts[0].text`, `content.role: "model"`, `timestamp`).

---

## 🎯 Success Criteria
1. `adk_bug_ticket_agent/templates/adk_agent/interact.html` is valid HTML5 with a modern chat UI, jQuery 3.7.1 AJAX integration, and working light/dark mode toggle.
2. `GET /agent/interact/`, `GET /agent/chat/`, and `GET /agent/` all serve the updated template with HTTP `200`.
3. `POST /agent/interact/` from the UI sends a payload conforming to `openapi.yaml` and renders the agent's Markdown response.
4. Automated tests pass and `curl` sanity checks succeed against the running Django server.
