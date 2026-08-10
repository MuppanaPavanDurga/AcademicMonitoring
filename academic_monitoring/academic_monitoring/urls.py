from django.contrib import admin
from django.urls import path, include

from django.views.generic import TemplateView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('accounts.urls')),
    path('student/', include('students.urls')),
    path('faculty/', include('faculty.urls')),
    path('hod/', include('hod.urls')),
    path('alumni/', include('alumni.urls')),
    path('notifications/', include('notifications.urls')),
    path('firebase-messaging-sw.js', 
         TemplateView.as_view(template_name="notifications/firebase-messaging-sw.js", content_type='application/javascript'), 
         name='firebase-messaging-sw.js'),
]

