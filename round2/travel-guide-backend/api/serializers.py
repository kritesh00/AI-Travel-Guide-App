from django.conf import settings

from api.schemas import (
    CandidateOut,
    JobOut,
    PlaceOut,
    PlaceSummary,
    UserOut,
)
from apps.places.models import Identification
from services import storage


def place_summary(place) -> PlaceSummary:
    return PlaceSummary(
        id=place.id, google_place_id=place.google_place_id, name=place.name,
        address=place.address, lat=place.lat, lng=place.lng,
    )


def place_to_out(place) -> PlaceOut:
    maps_url = (
        f"https://www.google.com/maps/search/?api=1&query={place.lat},{place.lng}"
        f"&query_place_id={place.google_place_id}"
    )
    return PlaceOut(
        **place_summary(place).model_dump(),
        description=place.description, history=place.history, architecture=place.architecture,
        significance=place.significance, visitor_info=place.visitor_info,
        facts=place.facts, maps_url=maps_url,
    )


def user_to_out(user) -> UserOut:
    sub = user.active_subscription()
    return UserOut(
        id=user.id, email=user.email, name=user.name,
        subscription_status="active" if sub else "free",
        subscription_expires_at=sub.expires_at if sub else None,
        created_at=user.created_at,
    )


def job_to_out(ident: Identification) -> JobOut:
    candidates = []
    if ident.status == Identification.Status.NEEDS_CONFIRMATION:
        candidates = [CandidateOut(index=i, **c) for i, c in enumerate(ident.candidates)]
    return JobOut(
        job_id=ident.id,
        status=ident.status,
        confidence=ident.confidence,
        place=place_to_out(ident.place) if ident.status == Identification.Status.COMPLETED and ident.place else None,
        candidates=candidates,
        error=ident.error or None,
        image_url=storage.get_storage().url(ident.image_key),
        created_at=ident.created_at,
    )
