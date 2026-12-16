import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture(autouse=True)
def test_settings(settings, tmp_path):
    """Never touch real AI/Google/S3 services from tests, whatever is in .env."""
    settings.AI_PROVIDER = "mock"
    settings.PLACES_PROVIDER = "mock"
    settings.STORAGE_BACKEND = "local"
    settings.MEDIA_ROOT = tmp_path
    settings.USE_CELERY = False
    settings.OTP_RESEND_SECONDS = 0
    settings.DEBUG_RETURN_OTP = True
    settings.FREE_DAILY_IDENTIFICATIONS = 2
    settings.PAYMENT_WEBHOOK_SECRET = "test-secret"
    settings.CONFIDENCE_THRESHOLD = 0.6


@pytest.fixture
def client():
    return TestClient(app)
