"""The image identification pipeline (steps 2-6 of the system design)."""
import logging
from dataclasses import asdict

from django.conf import settings
from django.utils import timezone

from apps.places.models import Identification, Place
from services import ai_client, places_client, storage

logger = logging.getLogger(__name__)
S = Identification.Status
MIME_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}


def _save(ident: Identification, **fields):
    for key, value in fields.items():
        setattr(ident, key, value)
    ident.save(update_fields=[*fields.keys(), "updated_at"])


def _identify(ident: Identification) -> dict | None:
    """Steps 2-4: VLM guesses, Google Places verifies, then check confidence."""
    image = storage.get_storage().read(ident.image_key)
    mime = MIME_TYPES.get(ident.image_key.rsplit(".", 1)[-1], "image/jpeg")
    gps = (ident.gps_lat, ident.gps_lng) if ident.gps_lat is not None else None

    guesses = ai_client.get_ai().identify(image, mime, gps)
    places = places_client.get_places_client()

    verified = []
    for guess in guesses[:3]:
        place = places.verify(guess["name"], guess.get("location", ""), *(gps or (None, None)))
        if place:
            verified.append({**asdict(place), "confidence": guess["confidence"]})
    if not verified:
        _save(ident, status=S.FAILED, error="We could not recognise a known place in this photo.")
        return None

    best = verified[0]
    if best["confidence"] < settings.CONFIDENCE_THRESHOLD:
        _save(ident, status=S.NEEDS_CONFIRMATION, candidates=verified)
        return None
    return best


def _complete(ident: Identification, chosen: dict):
    """Steps 5-6: write content (skipped if cached by google_place_id), save, finish."""
    place, _ = Place.objects.get_or_create(
        google_place_id=chosen["google_place_id"],
        defaults={k: chosen[k] for k in ("name", "address", "lat", "lng")},
    )
    if place.content_generated_at is None:
        content = ai_client.get_ai().generate_content(
            {"name": place.name, "address": place.address, "lat": place.lat, "lng": place.lng}
        )
        for key, value in content.items():
            setattr(place, key, value)
        place.content_generated_at = timezone.now()
        place.save()
    _save(ident, place=place, confidence=chosen["confidence"], status=S.COMPLETED, error="")


def run_identification(identification_id) -> None:
    """Entry point for both the Celery task and the FastAPI background task."""
    ident = Identification.objects.filter(pk=identification_id).first()
    if ident is None or ident.status != S.PENDING:
        return  # unknown job, or already handled (keeps retries safe)
    _save(ident, status=S.PROCESSING, error="")
    try:
        if ident.selected_index is not None:  # the user picked a candidate after a low-confidence result
            chosen = ident.candidates[ident.selected_index]
        else:
            chosen = _identify(ident)
        if chosen is not None:
            _complete(ident, chosen)
    except (ai_client.AIError, places_client.PlacesError) as exc:
        logger.warning("Identification %s failed: %s", ident.pk, exc)
        _save(ident, status=S.FAILED, error=str(exc)[:500])
    except Exception:
        logger.exception("Identification %s crashed", ident.pk)
        _save(ident, status=S.FAILED, error="Something went wrong while identifying this photo.")
