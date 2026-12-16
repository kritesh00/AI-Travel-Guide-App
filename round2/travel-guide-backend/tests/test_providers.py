"""Real-provider code paths, tested with faked HTTP so no keys or GPU are needed."""
import json

import httpx
import pytest

from services import ai_client, places_client


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("error", request=None, response=None)

    def json(self):
        return self._payload


def chat_payload(text):
    return {"choices": [{"message": {"content": text}}]}


def test_parse_json_handles_fences_and_prose():
    assert ai_client.parse_json('Sure!\n```json\n{"a": 1}\n```\nHope that helps') == {"a": 1}
    with pytest.raises(ai_client.AIError):
        ai_client.parse_json("no json here")


def test_openai_identify_sends_image_and_sorts_candidates(settings, monkeypatch):
    settings.AI_PROVIDER, settings.AI_API_KEY = "openai", "k"
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, body=json, headers=headers)
        reply = '{"candidates":[{"name":"B","confidence":0.2},{"name":"A","location":"X","confidence":1.4},{"name":"","confidence":1}]}'
        return FakeResponse(chat_payload(reply))

    monkeypatch.setattr(httpx, "post", fake_post)
    result = ai_client.get_ai().identify(b"\xff\xd8img", "image/jpeg", (27.7, 85.3))

    assert [c["name"] for c in result] == ["A", "B"]  # sorted, blank dropped
    assert result[0]["confidence"] == 1.0  # clamped
    assert sent["url"].endswith("/chat/completions") and sent["headers"]["Authorization"] == "Bearer k"
    parts = sent["body"]["messages"][0]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "27.7000" in parts[0]["text"]  # GPS hint included


def test_openai_content_is_trimmed_to_five_facts(settings, monkeypatch):
    settings.AI_PROVIDER = "openai"
    reply = json.dumps({"description": "d", "history": "h", "architecture": "a", "significance": "s",
                        "visitor_info": "v", "facts": [f"f{i}" for i in range(9)]})
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse(chat_payload(reply)))
    content = ai_client.get_ai().generate_content({"name": "Place"})
    assert len(content["facts"]) == 5 and content["history"] == "h"


def test_openai_http_error_becomes_ai_error(settings, monkeypatch):
    settings.AI_PROVIDER = "openai"
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse({}, status=500))
    with pytest.raises(ai_client.AIError):
        ai_client.get_ai().chat("sys", [{"role": "user", "content": "hi"}])


def test_google_places_verify(settings, monkeypatch):
    settings.PLACES_PROVIDER, settings.GOOGLE_PLACES_API_KEY = "google", "key"
    sent = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.update(body=json, headers=headers)
        return FakeResponse({"places": [{"id": "ChIJabc", "displayName": {"text": "Boudhanath"},
                                         "formattedAddress": "Kathmandu", "location": {"latitude": 27.7, "longitude": 85.3}}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    place = places_client.get_places_client().verify("Boudhanath Stupa", "Kathmandu", 27.7, 85.3)
    assert place.google_place_id == "ChIJabc" and place.lat == 27.7
    assert sent["headers"]["X-Goog-Api-Key"] == "key" and "locationBias" in sent["body"]

    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeResponse({}))
    assert places_client.get_places_client().verify("Nowhere") is None


def test_google_places_requires_key(settings):
    settings.PLACES_PROVIDER, settings.GOOGLE_PLACES_API_KEY = "google", ""
    with pytest.raises(places_client.PlacesError):
        places_client.get_places_client().verify("x")
