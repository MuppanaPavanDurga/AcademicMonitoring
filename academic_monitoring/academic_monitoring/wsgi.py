"""
WSGI config for academic_monitoring project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application
from academic_monitoring.firebase_init import initialize_firebase

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'academic_monitoring.settings')

application = get_wsgi_application()
initialize_firebase()
