import json
import os

import django
import pytest
from django.test import Client

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "web.settings")
os.environ.setdefault("DJANGO", "true")
django.setup()


@pytest.fixture
def client():
    return Client()


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/agent/",
        "/agent/interact/",
        "/agent/chat/",
    ],
)
def test_get_ui_routes_return_complete_template(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "text/html" in response["Content-Type"]

    html = response.content.decode("utf-8")
    expected_markers = [
        "IT Bug Assistant",
        'id="message-input"',
        'id="send-button"',
        'id="theme-toggle-btn"',
        'id="new-chat-btn"',
        'id="welcome-state"',
        'id="messages"',
        "jquery-3.7.1",
        "marked.min.js",
        "/agent/interact/",
        "AgentBugAssistant",
        "data-theme",
    ]
    for marker in expected_markers:
        assert marker in html, f"Missing expected marker {marker!r} on {path}"


def test_post_invalid_json_returns_400(client):
    response = client.post(
        "/agent/interact/",
        data="{not valid json",
        content_type="application/json",
    )
    assert response.status_code == 400
    assert response.json() == {"error": "Invalid JSON in request"}


def test_post_missing_required_fields_returns_400(client):
    response = client.post(
        "/agent/interact/",
        data=json.dumps({}),
        content_type="application/json",
    )
    assert response.status_code == 400
    assert response.json() == {"error": "Invalid payload structure."}


def test_post_empty_message_text_returns_400(client):
    payload = {
        "appName": "AgentBugAssistant",
        "userId": "user-123",
        "sessionId": "session-123",
        "newMessage": {"role": "user", "parts": [{"text": ""}]},
        "streaming": False,
    }
    response = client.post(
        "/agent/interact/",
        data=json.dumps(payload),
        content_type="application/json",
    )
    assert response.status_code == 400
    assert response.json() == {"error": "No message provided"}


def test_put_unsupported_method_returns_405(client):
    response = client.put("/agent/interact/")
    assert response.status_code == 405
    assert response.json() == {"error": "Unsupported method"}
