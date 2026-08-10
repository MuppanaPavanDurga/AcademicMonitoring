from django.urls import reverse
from accounts.models import UserProfile

def dashboard_url(request):
    if not request.user.is_authenticated:
        return {}
    
    try:
        profile = UserProfile.objects.get(user=request.user)
        role = profile.role
    except UserProfile.DoesNotExist:
        return {}
    
    url = "/"
    if role == 'HOD':
        url = reverse('hod_dashboard')
    elif role == 'FACULTY':
        url = reverse('faculty_dashboard')
    elif role == 'STUDENT':
        url = reverse('student_dashboard')
    elif role == 'ALUMNI':
        url = reverse('alumni_dashboard')
    
    # Don't show "Back to Dashboard" when already on the dashboard
    if request.path == url:
        return {}
        
    return {'dashboard_url': url}
