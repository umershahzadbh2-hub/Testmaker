"""Celery app (sirf tab kaam aata hai jab .env mein USE_CELERY=1 ho).
Worker chalane ke liye: scripts/run_worker.sh   (ya)   celery -A testmaker worker -l info"""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "testmaker.settings")

app = Celery("testmaker")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
