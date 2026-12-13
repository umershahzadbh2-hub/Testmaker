"""Celery tasks. Sirf worker aur USE_CELERY=1 par import hota hai (celery install hona chahiye)."""
from celery import shared_task

from . import services


@shared_task(bind=True, name="quiz.run_generation", ignore_result=True)
def run_generation_task(self, job_id):
    """Ek GenerationJob chalao. Kaam ki saari logic services.run_generation mein hai."""
    redelivered = bool((self.request.delivery_info or {}).get("redelivered"))
    services.run_queued_job(job_id, redelivered=redelivered)
