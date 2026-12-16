import io
from uuid import UUID

from django.conf import settings
from django.utils import timezone
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from PIL import Image

from api.db import close_db
from api.deps import get_current_user, get_user_place
from api.schemas import HistoryItem, JobOut, PlaceOut
from api.serializers import job_to_out, place_summary, place_to_out
from apps.places.models import Identification, Place
from apps.users.models import User
from services import jobs, storage
from services.exif import extract_gps

router = APIRouter(prefix="/places", tags=["Places"])
ALLOWED_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


@router.post("/identify", response_model=JobOut, status_code=202)
@close_db
def identify(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(..., description="Photo of a tourist attraction (JPEG, PNG or WebP)"),
    lat: float | None = Form(None, ge=-90, le=90, description="Optional. Overrides the photo's EXIF GPS."),
    lng: float | None = Form(None, ge=-180, le=180),
    user: User = Depends(get_current_user),
):
    """Upload a photo. Returns 202 with a job_id immediately; poll GET /jobs/{job_id} for the result."""
    ext = ALLOWED_TYPES.get(file.content_type or "")
    if ext is None:
        raise HTTPException(415, "Please upload a JPEG, PNG or WebP image.")
    if (lat is None) != (lng is None):
        raise HTTPException(422, "Send both lat and lng, or neither.")

    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"Image is larger than {settings.MAX_UPLOAD_MB} MB.")
    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception:
        raise HTTPException(400, "That file is not a valid image.")

    if not user.has_active_subscription():
        start_of_day = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
        used = Identification.objects.filter(user=user, created_at__gte=start_of_day).count()
        if used >= settings.FREE_DAILY_IDENTIFICATIONS:
            raise HTTPException(
                429, f"Free plan limit of {settings.FREE_DAILY_IDENTIFICATIONS} identifications a day reached. Upgrade to continue."
            )

    gps = (lat, lng) if lat is not None else extract_gps(data)
    ident = Identification.objects.create(
        user=user,
        image_key=storage.get_storage().save(data, ext),
        gps_lat=gps[0] if gps else None,
        gps_lng=gps[1] if gps else None,
    )
    try:
        jobs.enqueue_identification(ident.id, background_tasks)
    except Exception:
        ident.status, ident.error = Identification.Status.FAILED, "Job queue unavailable."
        ident.save(update_fields=["status", "error", "updated_at"])
        raise HTTPException(503, "Our processing queue is unavailable. Please try again shortly.")
    return job_to_out(ident)


@router.get("/history", response_model=list[HistoryItem])
@close_db
def history(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
):
    """Places the current user has identified, newest first."""
    rows = (
        Identification.objects.filter(user=user, status=Identification.Status.COMPLETED, place__isnull=False)
        .select_related("place")
        .order_by("-created_at")[offset : offset + limit]
    )
    store = storage.get_storage()
    return [
        HistoryItem(
            job_id=r.id, place=place_summary(r.place), confidence=r.confidence,
            image_url=store.url(r.image_key), identified_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/{place_id}", response_model=PlaceOut)
@close_db
def place_detail(place: Place = Depends(get_user_place)):
    """Full details for a place the user has identified."""
    return place_to_out(place)
