from celery import shared_task

from services.identification import run_identification


@shared_task(name="places.run_identification")
def run_identification_task(identification_id: str):
    run_identification(identification_id)
