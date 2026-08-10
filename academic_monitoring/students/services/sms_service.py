from twilio.rest import Client
from django.conf import settings

def send_sms(phone, message):
    """
    Sends an SMS using Twilio.
    Args:
        phone (str): The recipient's phone number (must include country code, e.g., +91).
        message (str): The message content.
    Returns:
        bool: True if sent successfully, False otherwise.
    """
    try:
        # 1. Clean/Format Phone Number
        phone = str(phone).strip()
        
        # Twilio requires E.164 format (e.g., +919876543210)
        # If the number doesn't start with +, assume it's an Indian number and add +91
        if not phone.startswith("+"):
            if len(phone) == 10:
                phone = "+91" + phone
            else:
                # If it's not 10 digits and no +, it might be invalid or already has country code without +
                # Attempt to add + if it looks like a full number (e.g. 919876543210)
                if len(phone) > 10 and phone.startswith("91"):
                     phone = "+" + phone
        
        print(f"\n[Twilio SMS] Sending to: {phone}")

        # 2. Initialize Client
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

        # 3. Send Message
        message_obj = client.messages.create(
            body=message,
            from_=settings.TWILIO_PHONE_NUMBER,
            to=phone
        )

        print(f"Status: Sent | SID: {message_obj.sid}")
        print("-" * 30 + "\n")
        return True

    except Exception as e:
        print(f"Twilio SMS Error: {e}")
        print("-" * 30 + "\n")
        return False
