import logging

from django.conf import settings
from django.db import connections

from services.identification import run_identification

logger = logging.getLogger(__name__)


def _run_in_background(identification_id: str) -> None:
    try:
        run_identification(identification_id)
    finally:
        connections.close_all()


def enqueue_identification(identification_id, background_tasks=None) -> None:
    """Celery + Redis in production; a FastAPI background task when USE_CELERY=false."""
    if settings.USE_CELERY:
        from apps.places.tasks import run_identification_task

        run_identification_task.delay(str(identification_id))
    else:
        background_tasks.add_task(_run_in_background, str(identification_id))
