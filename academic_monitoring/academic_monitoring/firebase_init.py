import firebase_admin
from firebase_admin import credentials
import os
from django.conf import settings

def initialize_firebase():
    """
    Initializes Firebase Admin SDK.
    """
    # Use the service account key file
    cred_path = os.path.join(settings.BASE_DIR, 'serviceAccountKey.json')
    
    if not os.path.exists(cred_path):
        print(f"Warning: Firebase service account key not found at {cred_path}")
        return

    try:
        if not firebase_admin._apps:
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred)
            print("Firebase Admin SDK initialized successfully.")
    except Exception as e:
        print(f"Error initializing Firebase Admin SDK: {e}")
