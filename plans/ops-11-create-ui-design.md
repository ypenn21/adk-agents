# Feature Implementation Plan: OPS-11 Create UI

## 📋 Todo Checklist
- [x] Task 1: Complete `adk_bug_ticket_agent/templates/adk_agent/interact.html` with modern CSS (light & dark mode variables, responsive chat layout, header with theme toggle, message bubbles, typing indicator, and input bar)
- [x] Task 2: Implement jQuery chat interaction logic in `adk_bug_ticket_agent/templates/adk_agent/interact.html` (`sessionId`/`userId` management, theme toggle persistence, `$.ajax` POST to `/agent/interact/`, Markdown rendering via `marked.js`, and error handling)
- [x] Task 3: Add automated Django UI & route tests in `tests/test_ui.py`
- [ ] Task 4: Run `uv run pytest tests/test_ui.py` and perform live server + `curl` sanity checks on `/`, `/agent/interact/`, and `/agent/chat/`

## 🔍 Analysis & Investigation

### Codebase Structure
- `adk_bug_ticket_agent/templates/adk_agent/interact.html`: Existing incomplete HTML template stub (41 lines). Already includes `<html lang="en" data-theme="light">`, Inter font, jQuery 3.7.1 CDN, `marked.min.js` CDN, and a partial `<header>` with the "IT Bug Assistant" brand.
- `adk_bug_ticket_agent/views.py`: Contains `interact_with_agent(request)` (lines 17–122). Handles `GET` by rendering `adk_agent/interact.html` (line 120) and `POST` by parsing `appName`, `userId`, `sessionId`, and `newMessage.parts[0].text`, invoking the ADK `Runner`, and returning `{"content": {"parts": [{"text": ...}], "role": "model"}, "timestamp": ...}`.
- `adk_bug_ticket_agent/urls.py`: Maps `""`, `"interact/"`, and `"chat/"` to `views.interact_with_agent`.
- `web/urls.py`: Mounts `""` to `agent_views.interact_with_agent` and `"agent/"` to `include("adk_bug_ticket_agent.urls")`.

### Current Architecture
- Django serves both the HTML UI (`GET /`, `GET /agent/interact/`, `GET /agent/chat/`) and the JSON chat API (`POST /agent/interact/`, `POST /agent/chat/`) through `interact_with_agent`.
- No new Django views, models, or URL routes are required; the existing MVT setup already serves `adk_agent/interact.html`.

### Dependencies & Integration Points
- **jQuery 3.7.1** (`https://code.jquery.com/jquery-3.7.1.min.js`): Already referenced in `interact.html` for DOM manipulation and `$.ajax` requests.
- **Marked.js** (`https://cdn.jsdelivr.net/npm/marked/marked.min.js`): Already referenced in `interact.html` for rendering Markdown in agent responses.
- **Google Fonts (Inter)**: Already referenced in `interact.html`.

### Considerations & Challenges
- **FOUC Prevention**: Dark mode preference must be applied to `<html data-theme="...">` in `<head>` before body render using `localStorage.getItem('theme')` (falling back to `window.matchMedia('(prefers-color-scheme: dark)')`).
- **XSS Safety**: User messages must be inserted with `.text()` (never raw `.html()`). Agent Markdown responses rendered via `marked.parse()` should be scoped to the assistant bubble.
- **ADK / Django Separation**: No changes to `adk_bug_ticket_agent/agent.py` or `tools/` are needed, preserving Vertex AI serialization compatibility.

### Resolved Design Decisions
None — all paths were clear from requirements and codebase exploration.

## 📐 Technical Specification & Design

### Component Architecture
The UI is a single self-contained Django template (`adk_bug_ticket_agent/templates/adk_agent/interact.html`) structured into:
1. **Head & Theme Bootstrap**: FOUC-prevention inline script + CSS custom properties for `light` and `dark` themes.
2. **App Header**: Brand icon, title ("IT Bug Assistant"), online status pill, and a Dark/Light mode toggle button + "New Chat" button.
3. **Chat Viewport (`#chat-messages`)**: Scrollable message list with welcome state, user message bubbles, assistant message bubbles (Markdown-rendered), and an animated typing indicator.
4. **Input Bar (`#chat-form`)**: Auto-resizing `<textarea id="message-input">` and `<button id="send-btn">` wired via jQuery.

### Mermaid Diagram
```mermaid
sequenceDiagram
    participant U as User Browser (jQuery)
    participant D as Django View (interact_with_agent)
    participant A as ADK Runner (root_agent)

    U->>D: GET /agent/interact/
    D-->>U: 200 OK (interact.html)
    U->>U: Init theme & sessionId in localStorage
    U->>D: POST /agent/interact/ (appName, userId, sessionId, newMessage)
    D->>A: runner.run_async(user_id, session_id, new_message)
    A-->>D: Final response event
    D-->>U: 200 OK {content: {parts: [{text}], role: "model"}, timestamp}
    U->>U: Render Markdown response with marked.parse()
```

### Schemas & Models
No database schema or Django model changes required.

**POST `/agent/interact/` Request Payload**:
```json
{
  "appName": "adk_bug_ticket_agent",
  "userId": "web-user-<uuid>",
  "sessionId": "session-<uuid>",
  "newMessage": {
    "role": "user",
    "parts": [{ "text": "User message text" }]
  }
}
```

**POST `/agent/interact/` Response Payload (200 OK)**:
```json
{
  "content": {
    "parts": [{ "text": "Model response text" }],
    "role": "model"
  },
  "timestamp": 1700000000.0
}
```

### API & Code Signatures
- Existing view: `async def interact_with_agent(request) -> HttpResponse | JsonResponse` in `adk_bug_ticket_agent/views.py` (unchanged).
- Template path: `adk_bug_ticket_agent/templates/adk_agent/interact.html`.

## 📝 Step-by-Step Implementation Steps

1. **Step 1: Complete `interact.html` with styling, layout, and jQuery chat logic**
   - **Files to modify**: `adk_bug_ticket_agent/templates/adk_agent/interact.html`
   - **Changes needed**:
     - Add FOUC-prevention script in `<head>` to set `document.documentElement.setAttribute('data-theme', savedTheme)`.
     - Add `<style>` block with CSS variables for `:root[data-theme="light"]` and `:root[data-theme="dark"]`, styling the header, theme toggle button, chat container, user/model message bubbles, code blocks, typing indicator, and fixed bottom input bar.
     - Complete `<header>` with a `#theme-toggle` button and `#new-chat-btn` button.
     - Add `<main id="chat-container">` with `#chat-messages` and a welcome message.
     - Add `<footer>` with `<form id="chat-form">`, `<textarea id="message-input">`, and `<button id="send-btn" type="submit">`.
     - Add `<script>` using `$(document).ready(...)` to:
       - Manage `userId` and `sessionId` in `localStorage`.
       - Handle `#theme-toggle` click and persist `theme` in `localStorage`.
       - Handle `#new-chat-btn` click to reset `sessionId` and clear `#chat-messages`.
       - Handle `#chat-form` submit and `Enter` key (without `Shift`) to send `$.ajax({ url: '/agent/interact/', method: 'POST', contentType: 'application/json', data: JSON.stringify(...) })`.
       - Show/hide typing indicator, append user message (escaped via `.text()`), append model response (rendered via `marked.parse()`), and display inline error messages on failure.
   - **Implementation Notes**: Keep `appName` set to `"adk_bug_ticket_agent"`. Disable `#send-btn` while a request is in flight to prevent duplicate submissions.
   - **Status**: `- [x]`

2. **Step 2: Add automated tests for UI rendering and routes**
   - **Files to create**: `tests/test_ui.py`
   - **Changes needed**:
     - Use Django's `Client` to test `GET /`, `GET /agent/interact/`, and `GET /agent/chat/` return HTTP `200` and contain key UI elements (`id="chat-form"`, `id="message-input"`, `id="send-btn"`, `id="theme-toggle"`, `jquery-3.7.1.min.js`).
   - **Implementation Notes**: Ensure `tests/test_ui.py` works with `uv run pytest tests/test_ui.py`.
   - **Status**: `- [x]`

## 🧪 Verification & Testing Strategy
- **Unit/Integration Tests**:
  - Run `uv run pytest tests/test_ui.py`
  - Expected: All tests pass with 0 failures.
- **Live Server & `curl` Sanity Checks**:
  - Start Django dev server: `uv run python manage.py runserver 0.0.0.0:8000`
  - Run `curl` checks:
    - `curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/` -> `200`
    - `curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/agent/interact/` -> `200`
    - `curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/agent/chat/` -> `200`

## 🎯 Success Criteria
1. `adk_bug_ticket_agent/templates/adk_agent/interact.html` renders a complete, modern chat UI with working light/dark mode toggle, chat input box, and send button powered by jQuery.
2. Submitting a message sends a valid `POST /agent/interact/` request matching the backend schema and renders the assistant's Markdown response.
3. `uv run pytest tests/test_ui.py` passes.
4. Live server `curl` sanity checks on `/`, `/agent/interact/`, and `/agent/chat/` return HTTP `200`.
