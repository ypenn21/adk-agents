import json
import os

import django
import pytest
from django.test import AsyncClient

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "web.settings")
django.setup()


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/", "/agent/", "/agent/interact/", "/agent/chat/"])
async def test_ui_get_endpoints_return_200_with_expected_elements(path):
    """Verify UI GET endpoints return HTTP 200 and render the chat template."""
    client = AsyncClient()
    response = await client.get(path)

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert "IT Bug Assistant" in html
    assert "jquery-3.7.1.min.js" in html
    assert "data-theme" in html
    assert 'id="chat-messages"' in html
    assert 'id="chat-form"' in html
    assert 'id="message-input"' in html
    assert 'id="send-button"' in html
    assert 'id="theme-toggle"' in html
    assert 'id="new-chat-btn"' in html
    assert "/agent/interact/" in html


@pytest.mark.asyncio
async def test_interact_post_invalid_json_returns_400():
    """Verify POST /agent/interact/ rejects malformed JSON with HTTP 400."""
    client = AsyncClient()
    response = await client.post(
        "/agent/interact/",
        data=b"{invalid-json",
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"error": "Invalid JSON in request"}


@pytest.mark.asyncio
async def test_interact_post_missing_fields_returns_400():
    """Verify POST /agent/interact/ rejects incomplete payloads with HTTP 400."""
    client = AsyncClient()
    response = await client.post(
        "/agent/interact/",
        data=json.dumps({"appName": "AgentBugAssistant"}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"error": "Invalid payload structure."}


@pytest.mark.asyncio
async def test_interact_post_empty_text_returns_400():
    """Verify POST /agent/interact/ rejects empty message text with HTTP 400."""
    client = AsyncClient()
    payload = {
        "appName": "AgentBugAssistant",
        "userId": "user-test",
        "sessionId": "session-test",
        "newMessage": {"role": "user", "parts": [{"text": ""}]},
        "streaming": False,
    }
    response = await client.post(
        "/agent/interact/",
        data=json.dumps(payload),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"error": "No message provided"}


@pytest.mark.asyncio
async def test_interact_unsupported_method_returns_405():
    """Verify unsupported HTTP methods on /agent/interact/ return HTTP 405."""
    client = AsyncClient()
    response = await client.put("/agent/interact/")

    assert response.status_code == 405
    assert response.json() == {"error": "Unsupported method"}
