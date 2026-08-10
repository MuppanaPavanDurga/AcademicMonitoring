from django.urls import path
from .views import save_fcm_token, remove_fcm_token

urlpatterns = [
    path('save-token/', save_fcm_token, name='save_fcm_token'),
    path('remove-token/', remove_fcm_token, name='remove_fcm_token'),
]
