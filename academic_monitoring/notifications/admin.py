from django.contrib import admin
from .models import Alert, FCMToken

admin.site.register(Alert)

@admin.register(FCMToken)
class FCMTokenAdmin(admin.ModelAdmin):
    list_display = ('user', 'token', 'updated_at')
    search_fields = ('user__username', 'token')
