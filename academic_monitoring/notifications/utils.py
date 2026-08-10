import firebase_admin
from firebase_admin import messaging
from .models import FCMToken
import logging

logger = logging.getLogger(__name__)

def send_push_notification(user, title, body, data=None):
    """
    Sends a push notification to all registered tokens for a specific user.
    """
    tokens = FCMToken.objects.filter(user=user).values_list('token', flat=True)
    
    if not tokens:
        logger.warning(f"No FCM tokens found for user: {user.username}")
        return False

    messages = []
    for token in tokens:
        message = messaging.Message(
            notification=messaging.Notification(
                title=title,
                body=body,
            ),
            data={
                "title": title,
                "body": body,
                **(data or {})
            },
            token=token,
            webpush=messaging.WebpushConfig(
                headers={
                    "Urgency": "high",
                    "TTL": "86400" # 24 hours
                }
            )
        )
        messages.append(message)

    try:
        # send_each is the current method for multiple tokens in SDK v7+
        response = messaging.send_each(messages)
        logger.info(f"Successfully sent {response.success_count} messages; "
                    f"failures: {response.failure_count}")
        
        # Optional: Handle invalid tokens (cleanup database)
        if response.failure_count > 0:
            for idx, resp in enumerate(response.responses):
                if not resp.success:
                    # In a real app, you might want to remove invalid tokens here
                    # logger.info(f"Token {tokens[idx]} failed: {resp.exception}")
                    pass
                    
        return response.success_count > 0
    except Exception as e:
        logger.error(f"Error sending push notification via Firebase Admin SDK: {e}")
        return False

def send_group_push_notification(users_queryset, title, body, data=None):
    """
    Sends a push notification to a list of users.
    """
    success = False
    for user in users_queryset:
        if send_push_notification(user, title, body, data):
            success = True
    return success
