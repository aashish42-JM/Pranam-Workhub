"""WSGI config for Pranam WorkHub."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pranam_workhub.settings")

application = get_wsgi_application()
