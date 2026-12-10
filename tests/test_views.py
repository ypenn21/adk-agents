"""Automated Django view tests for OPS-11 UI and interaction endpoints."""

import json
import os

import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "web.settings")
django.setup()

from django.test import AsyncClient  # noqa: E402


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/agent/", "/agent/interact/", "/agent/chat/"])
async def test_get_agent_ui_routes_return_200_and_expected_elements(path):
    """GET requests to all agent UI routes should return 200 with chat UI markup."""
    client = AsyncClient()
    response = await client.get(path)

    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert 'data-theme="light"' in html
    assert 'id="chat-form"' in html
    assert 'id="message-input"' in html
    assert 'id="send-button"' in html
    assert 'id="theme-toggle"' in html
    assert 'id="new-chat-btn"' in html
    assert "/agent/interact/" in html


@pytest.mark.asyncio
async def test_post_interact_invalid_json_returns_400():
    """POST /agent/interact/ with malformed JSON should return HTTP 400."""
    client = AsyncClient()
    response = await client.post(
        "/agent/interact/",
        data="{not-valid-json",
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"error": "Invalid JSON in request"}


@pytest.mark.asyncio
async def test_post_interact_missing_fields_returns_400():
    """POST /agent/interact/ with missing required fields should return HTTP 400."""
    client = AsyncClient()
    response = await client.post(
        "/agent/interact/",
        data=json.dumps({"appName": "AgentBugAssistant"}),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"error": "Invalid payload structure."}


@pytest.mark.asyncio
async def test_post_interact_empty_message_text_returns_400():
    """POST /agent/interact/ with empty message text should return HTTP 400."""
    client = AsyncClient()
    payload = {
        "appName": "AgentBugAssistant",
        "userId": "test_user",
        "sessionId": "test_session",
        "newMessage": {"role": "user", "parts": [{"text": ""}]},
    }
    response = await client.post(
        "/agent/interact/",
        data=json.dumps(payload),
        content_type="application/json",
    )

    assert response.status_code == 400
    assert response.json() == {"error": "No message provided"}


@pytest.mark.asyncio
async def test_put_interact_returns_405():
    """Unsupported HTTP methods on /agent/interact/ should return HTTP 405."""
    client = AsyncClient()
    response = await client.put("/agent/interact/")

    assert response.status_code == 405
    assert response.json() == {"error": "Unsupported method"}
