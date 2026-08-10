from twilio.rest import Client
from django.conf import settings

def send_whatsapp_message(phone, message):
    """
    Sends a WhatsApp message using Twilio.
    Args:
        phone (str): The recipient's phone number (must include country code, e.g., +91).
        message (str): The message content.
    Returns:
        bool: True if sent successfully, False otherwise.
    """
    try:
        # 1. Clean/Format Phone Number
        phone = str(phone).strip()
        
        # Twilio WhatsApp requires 'whatsapp:' prefix and E.164 format
        if not phone.startswith("+"):
            if len(phone) == 10:
                phone = "+91" + phone
            elif len(phone) > 10 and phone.startswith("91"):
                 phone = "+" + phone
        
        # Ensure 'whatsapp:' prefix
        to_whatsapp_number = f"whatsapp:{phone}"
        from_whatsapp_number = f"whatsapp:{settings.TWILIO_WHATSAPP_NUMBER}"

        print(f"\n[Twilio WhatsApp] Sending to: {to_whatsapp_number}")

        # 2. Initialize Client
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

        # 3. Send Message
        message_obj = client.messages.create(
            body=message,
            from_=from_whatsapp_number,
            to=to_whatsapp_number
        )

        print(f"Status: Sent | SID: {message_obj.sid}")
        print("-" * 30 + "\n")
        return True

    except Exception as e:
        print(f"Twilio WhatsApp Error: {e}")
        print("-" * 30 + "\n")
        return False
