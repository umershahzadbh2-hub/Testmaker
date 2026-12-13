"""Server ke liye: Django + admin ki static files (WhiteNoise)."""
import os

from testmaker.wsgi import application as django_app
import django.contrib.admin
from whitenoise import WhiteNoise

application = WhiteNoise(django_app, root=os.path.join(os.path.dirname(django.contrib.admin.__file__), "static"),
                         prefix="static/")
