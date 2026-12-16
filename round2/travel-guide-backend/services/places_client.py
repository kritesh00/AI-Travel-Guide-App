"""Place verification. Google Places API (New) when PLACES_PROVIDER=google, otherwise a mock."""
import re
from dataclasses import dataclass

import httpx
from django.conf import settings


class PlacesError(Exception):
    pass


@dataclass
class VerifiedPlace:
    google_place_id: str
    name: str
    address: str
    lat: float
    lng: float


MOCK_COORDS = {
    "eiffel tower": (48.8584, 2.2945),
    "taj mahal": (27.1751, 78.0421),
    "boudhanath stupa": (27.7215, 85.3620),
    "pashupatinath temple": (27.7105, 85.3488),
    "colosseum": (41.8902, 12.4922),
    "swayambhunath stupa": (27.7149, 85.2906),
}


class MockPlaces:
    def verify(self, name: str, location_hint: str = "", lat=None, lng=None) -> VerifiedPlace | None:
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        coords = MOCK_COORDS.get(name.lower(), (0.0, 0.0))
        return VerifiedPlace(f"mock_{slug}", name, location_hint or "Mock address", coords[0], coords[1])


class GooglePlaces:
    URL = "https://places.googleapis.com/v1/places:searchText"

    def verify(self, name: str, location_hint: str = "", lat=None, lng=None) -> VerifiedPlace | None:
        if not settings.GOOGLE_PLACES_API_KEY:
            raise PlacesError("GOOGLE_PLACES_API_KEY is not set.")
        body: dict = {"textQuery": f"{name} {location_hint}".strip(), "maxResultCount": 1}
        if lat is not None and lng is not None:
            body["locationBias"] = {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": 50000.0}}
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": settings.GOOGLE_PLACES_API_KEY,
            "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.location",
        }
        try:
            resp = httpx.post(self.URL, json=body, headers=headers, timeout=15)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise PlacesError(f"Google Places request failed: {exc}") from exc
        results = resp.json().get("places") or []
        if not results:
            return None
        p = results[0]
        return VerifiedPlace(
            google_place_id=p["id"],
            name=p.get("displayName", {}).get("text", name),
            address=p.get("formattedAddress", ""),
            lat=p["location"]["latitude"],
            lng=p["location"]["longitude"],
        )


def get_places_client():
    return GooglePlaces() if settings.PLACES_PROVIDER == "google" else MockPlaces()
