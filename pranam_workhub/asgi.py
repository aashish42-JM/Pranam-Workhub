"""ASGI config for Pranam WorkHub."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pranam_workhub.settings")

application = get_asgi_application()
