from django.contrib import admin
from django.contrib.auth.models import User
from django.contrib.auth.hashers import make_password
from accounts.models import UserProfile
from .models import AlumniRequest, AlumniProfile


@admin.register(AlumniRequest)
class AlumniRequestAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "roll_no",
        "department",
        "graduation_year",
        "status"
    )
    list_filter = ("status",)

    def save_model(self, request, obj, form, change):
        # Check if status is changing to APPROVED
        is_becoming_approved = False
        if change:
            old_obj = AlumniRequest.objects.get(pk=obj.pk)
            if old_obj.status != "APPROVED" and obj.status == "APPROVED":
                is_becoming_approved = True
        elif obj.status == "APPROVED":
            is_becoming_approved = True

        super().save_model(request, obj, form, change)

        if is_becoming_approved:
            from django.core.mail import send_mail
            from django.conf import settings
            from django.utils.crypto import get_random_string

            roll_no = obj.roll_no
            # Generate a temporary password
            temp_password = get_random_string(length=10)

            # 1️⃣ Create or Update User
            user, created = User.objects.get_or_create(
                username=roll_no,
                defaults={
                    "first_name": obj.full_name,
                    "email": obj.email,
                }
            )
            user.set_password(temp_password)
            user.email = obj.email  # Ensure email is set even if user existed
            user.save()

            # 2️⃣ Create UserProfile
            UserProfile.objects.get_or_create(
                user=user,
                defaults={"role": "ALUMNI"}
            )

            # 3️⃣ Create AlumniProfile
            AlumniProfile.objects.get_or_create(
                user=user,
                alumni_request=obj
            )

            # 4️⃣ Send Credentials Email
            if obj.email:
                subject = "Welcome to CampusAI Alumni Network - Your Credentials"
                message = f"""
                Hello {obj.full_name},

                Congratulations! Your alumni registration request has been approved.
                You can now log in to the CampusAI platform to mentor students and connect with faculty.

                Your Credentials:
                Username: {roll_no}
                Password: {temp_password}

                Login Link: {request.build_absolute_uri('/')}

                Please change your password after your first login.

                Best Regards,
                Academic Administration
                """
                try:
                    send_mail(
                        subject,
                        message,
                        settings.EMAIL_HOST_USER,
                        [obj.email],
                        fail_silently=True,
                    )
                except Exception as e:
                    print(f"Failed to send email to {obj.email}: {e}")
