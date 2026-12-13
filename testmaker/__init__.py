# Celery optional hai: install na ho (USE_CELERY=0) to project pehle ki tarah chalta hai.
try:
    from .celery import app as celery_app
    __all__ = ("celery_app",)
except ModuleNotFoundError as _e:
    if _e.name != "celery":
        raise
    celery_app = None
