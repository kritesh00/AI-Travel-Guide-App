from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from api.db import close_db
from api.deps import get_current_user
from api.schemas import ConfirmRequest, JobOut
from api.serializers import job_to_out
from apps.places.models import Identification
from apps.users.models import User
from services import jobs

router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _get_job(job_id: UUID, user: User) -> Identification:
    ident = Identification.objects.select_related("place").filter(pk=job_id, user=user).first()
    if ident is None:
        raise HTTPException(404, "Job not found.")
    return ident


@router.get("/{job_id}", response_model=JobOut)
@close_db
def job_status(job_id: UUID, user: User = Depends(get_current_user)):
    """Poll an identification job. status: pending, processing, needs_confirmation, completed, failed."""
    return job_to_out(_get_job(job_id, user))


@router.post("/{job_id}/confirm", response_model=JobOut, status_code=202)
@close_db
def confirm_candidate(
    job_id: UUID,
    body: ConfirmRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
):
    """Low-confidence fallback: pick one of the candidates returned by the job, then keep polling."""
    ident = _get_job(job_id, user)
    if ident.status != Identification.Status.NEEDS_CONFIRMATION:
        raise HTTPException(409, "This job is not waiting for confirmation.")
    if body.candidate_index >= len(ident.candidates):
        raise HTTPException(400, "candidate_index is out of range.")
    ident.selected_index = body.candidate_index
    ident.status = Identification.Status.PENDING
    ident.save(update_fields=["selected_index", "status", "updated_at"])
    jobs.enqueue_identification(ident.id, background_tasks)
    return job_to_out(ident)
