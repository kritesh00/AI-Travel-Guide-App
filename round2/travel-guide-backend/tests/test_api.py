import hashlib
import hmac
import io
import json
import os

import pytest
from PIL import Image

# The API runs Django ORM calls in worker threads, so tests need real commits.
pytestmark = pytest.mark.django_db(transaction=True)


def photo(clear: bool = True, seed: int = 0) -> bytes:
    """A noise JPEG. 'clear' ones are big enough for the mock AI to be confident."""
    size = 120 if clear else 8
    img = Image.frombytes("RGB", (size, size), (bytes([seed]) * 3) + os.urandom(size * size * 3 - 3))
    buf = io.BytesIO()
    img.save(buf, format="JPEG" if clear else "PNG")
    return buf.getvalue()


def login(client, email="traveller@example.com"):
    code = client.post("/auth/send-otp", json={"email": email}).json()["dev_otp"]
    body = client.post("/auth/verify-otp", json={"email": email, "code": code}).json()
    return {"Authorization": f"Bearer {body['access_token']}"}


def identify(client, headers, clear=True):
    data = photo(clear)
    mime = "image/jpeg" if clear else "image/png"
    return client.post("/places/identify", headers=headers, files={"file": ("p", data, mime)})


def webhook(client, payload: dict, secret="test-secret"):
    raw = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/webhooks/payment", content=raw, headers={"X-Signature": sig})


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_protected_routes_need_a_token(client):
    for method, path in [("get", "/user/profile"), ("get", "/places/history"), ("get", "/subscription")]:
        assert getattr(client, method)(path).status_code == 401
    assert client.get("/user/profile", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_otp_login_signup_and_wrong_code(client):
    code = client.post("/auth/send-otp", json={"email": "New@Example.com"}).json()["dev_otp"]
    wrong = "000000" if code != "000000" else "111111"
    assert client.post("/auth/verify-otp", json={"email": "new@example.com", "code": wrong}).status_code == 400

    ok = client.post("/auth/verify-otp", json={"email": "new@example.com", "code": code})
    assert ok.status_code == 200 and ok.json()["is_new_user"] is True

    # a code can be used only once
    assert client.post("/auth/verify-otp", json={"email": "new@example.com", "code": code}).status_code == 400

    # second login is not a new user
    code2 = client.post("/auth/send-otp", json={"email": "new@example.com"}).json()["dev_otp"]
    again = client.post("/auth/verify-otp", json={"email": "new@example.com", "code": code2})
    assert again.json()["is_new_user"] is False


def test_otp_locks_after_too_many_attempts(client, settings):
    settings.OTP_MAX_ATTEMPTS = 3
    code = client.post("/auth/send-otp", json={"email": "x@example.com"}).json()["dev_otp"]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(3):
        assert client.post("/auth/verify-otp", json={"email": "x@example.com", "code": wrong}).status_code == 400
    assert client.post("/auth/verify-otp", json={"email": "x@example.com", "code": code}).status_code == 429


def test_identify_poll_details_history_and_chat(client):
    h = login(client)
    r = identify(client, h)
    assert r.status_code == 202
    job_id = r.json()["job_id"]

    job = client.get(f"/jobs/{job_id}", headers=h).json()  # background task already ran
    assert job["status"] == "completed"
    place = job["place"]
    assert 4 <= len(place["facts"]) <= 5
    assert place["history"] and place["visitor_info"] and place["maps_url"].startswith("https://www.google.com/maps")

    assert client.get(f"/places/{place['id']}", headers=h).json()["name"] == place["name"]
    hist = client.get("/places/history", headers=h).json()
    assert [i["job_id"] for i in hist] == [job_id]

    # chat keeps context per place
    assert client.get(f"/chat/{place['id']}/history", headers=h).json() == []
    first = client.post(f"/chat/{place['id']}/message", headers=h, json={"message": "When should I visit?"})
    assert first.status_code == 200 and place["name"] in first.json()["assistant_message"]["content"]
    client.post(f"/chat/{place['id']}/message", headers=h, json={"message": "Is there a ticket?"})
    msgs = client.get(f"/chat/{place['id']}/history", headers=h).json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]


def test_users_cannot_see_each_others_data(client):
    alice, bob = login(client, "alice@example.com"), login(client, "bob@example.com")
    job = identify(client, alice).json()["job_id"]
    place_id = client.get(f"/jobs/{job}", headers=alice).json()["place"]["id"]

    assert client.get(f"/jobs/{job}", headers=bob).status_code == 404
    assert client.get(f"/places/{place_id}", headers=bob).status_code == 404
    assert client.post(f"/chat/{place_id}/message", headers=bob, json={"message": "hi"}).status_code == 404
    assert client.get("/places/history", headers=bob).json() == []


def test_place_content_is_cached_by_google_place_id(client):
    from apps.places.models import Place

    h = login(client)
    data = photo(True)
    for _ in range(2):  # same photo twice -> same place
        client.post("/places/identify", headers=h, files={"file": ("p", data, "image/jpeg")})
    assert Place.objects.count() == 1


def test_low_confidence_asks_user_then_completes(client):
    h = login(client)
    job_id = identify(client, h, clear=False).json()["job_id"]
    job = client.get(f"/jobs/{job_id}", headers=h).json()
    assert job["status"] == "needs_confirmation" and len(job["candidates"]) == 3 and job["place"] is None

    assert client.post(f"/jobs/{job_id}/confirm", headers=h, json={"candidate_index": 1}).status_code == 202
    done = client.get(f"/jobs/{job_id}", headers=h).json()
    assert done["status"] == "completed"
    assert done["place"]["google_place_id"] == job["candidates"][1]["google_place_id"]

    # cannot confirm twice
    assert client.post(f"/jobs/{job_id}/confirm", headers=h, json={"candidate_index": 0}).status_code == 409


def test_upload_validation(client):
    h = login(client)
    bad_type = client.post("/places/identify", headers=h, files={"file": ("a.txt", b"hello", "text/plain")})
    assert bad_type.status_code == 415
    fake_image = client.post("/places/identify", headers=h, files={"file": ("a.jpg", b"not an image", "image/jpeg")})
    assert fake_image.status_code == 400
    only_lat = client.post("/places/identify", headers=h, data={"lat": "27.7"}, files={"file": ("p", photo(), "image/jpeg")})
    assert only_lat.status_code == 422


def test_ai_failure_marks_job_failed(client, monkeypatch):
    from services import ai_client

    def boom(*a, **k):
        raise ai_client.AIError("model is down")

    monkeypatch.setattr(ai_client.MockAI, "identify", boom)
    h = login(client)
    job_id = identify(client, h).json()["job_id"]
    job = client.get(f"/jobs/{job_id}", headers=h).json()
    assert job["status"] == "failed" and "model is down" in job["error"]


def test_profile(client):
    h = login(client)
    assert client.get("/user/profile", headers=h).json()["subscription_status"] == "free"
    updated = client.put("/user/profile", headers=h, json={"name": "  Asha  "}).json()
    assert updated["name"] == "Asha"


def test_free_limit_then_subscription_unlocks(client):
    h = login(client)
    assert identify(client, h).status_code == 202
    assert identify(client, h).status_code == 202
    assert identify(client, h).status_code == 429  # free limit is 2 in tests

    checkout = client.post("/subscription/checkout", headers=h, json={"plan": "pro_monthly"})
    assert checkout.status_code == 201
    ref = checkout.json()["provider_ref"]
    assert client.get("/subscription", headers=h).json()["is_active"] is False  # not paid yet

    assert webhook(client, {"type": "payment.succeeded", "provider_ref": ref}).json() == {"status": "processed"}
    assert webhook(client, {"type": "payment.succeeded", "provider_ref": ref}).json() == {"status": "already_processed"}

    sub = client.get("/subscription", headers=h).json()
    assert sub["is_active"] and sub["plan"] == "pro_monthly"
    assert client.get("/user/profile", headers=h).json()["subscription_status"] == "active"
    assert identify(client, h).status_code == 202  # unlimited now


def test_failed_payment_does_not_activate(client):
    h = login(client)
    ref = client.post("/subscription/checkout", headers=h, json={"plan": "pro_yearly"}).json()["provider_ref"]
    assert webhook(client, {"type": "payment.failed", "provider_ref": ref}).status_code == 200
    assert client.get("/subscription", headers=h).json()["is_active"] is False


def test_checkout_and_webhook_guards(client):
    h = login(client)
    assert client.post("/subscription/checkout", headers=h, json={"plan": "gold"}).status_code == 422
    raw = b'{"type":"payment.succeeded","provider_ref":"x"}'
    assert client.post("/webhooks/payment", content=raw).status_code == 401
    assert client.post("/webhooks/payment", content=raw, headers={"X-Signature": "bad"}).status_code == 401
    assert webhook(client, {"type": "payment.succeeded", "provider_ref": "nope"}).status_code == 404
    assert webhook(client, {"type": "payment.succeeded", "provider_ref": "x"}, secret="wrong").status_code == 401
