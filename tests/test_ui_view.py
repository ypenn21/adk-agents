import json
import os

os.environ.setdefault("DJANGO", "true")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "web.settings")

import django

django.setup()

import pytest
from django.test import Client


@pytest.fixture
def client():
    return Client()


@pytest.mark.parametrize("url", ["/", "/agent/", "/agent/interact/", "/agent/chat/"])
def test_get_ui_routes_return_200_and_render_template(client, url):
    response = client.get(url)

    assert response.status_code == 200
    body = response.content.decode("utf-8")
    assert "text/html" in response["Content-Type"]
    assert "message-input" in body
    assert "send-button" in body
    assert "theme-toggle" in body
    assert "new-chat-btn" in body
    assert "jquery" in body.lower()
    assert "data-theme" in body
    assert "/agent/interact/" in body

    if response.templates:
        template_names = [t.name for t in response.templates]
        assert "adk_agent/interact.html" in template_names


def test_post_interact_missing_fields_returns_400(client):
    response = client.post(
        "/agent/interact/",
        data=json.dumps({}),
        content_type="application/json",
    )

    assert response.status_code == 400
    data = response.json()
    assert "error" in data


def test_post_interact_invalid_json_returns_400(client):
    response = client.post(
        "/agent/interact/",
        data="{not-valid-json",
        content_type="application/json",
    )

    assert response.status_code == 400
    data = response.json()
    assert "error" in data


def test_put_interact_returns_405(client):
    response = client.put("/agent/interact/")

    assert response.status_code == 405
    data = response.json()
    assert "error" in data
