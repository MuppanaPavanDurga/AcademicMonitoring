from django.db import models
from django.contrib.auth.models import User

class StudentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    roll_no = models.CharField(max_length=20, unique=True)
    department = models.CharField(max_length=50)
    section = models.CharField(max_length=10)
    
    # NLP-friendly fields (Safe Migration)
    department_fk = models.ForeignKey('academic_core.Department', on_delete=models.SET_NULL, null=True, blank=True)
    section_fk = models.ForeignKey('academic_core.Section', on_delete=models.SET_NULL, null=True, blank=True)
    batch = models.ForeignKey('academic_core.Batch', on_delete=models.SET_NULL, null=True, blank=True)
    
    GENDER_CHOICES = (
        ('Male', 'Male'),
        ('Female', 'Female'),
        ('Other', 'Other'),
    )
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES, null=True, blank=True)
    
    STATUS_CHOICES = (
        ('Promoted', 'Promoted'),
        ('Detained', 'Detained'),
        ('Graduated', 'Graduated'),
    )
    academic_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Promoted')

    email = models.CharField(max_length=30)
    mobile_no = models.CharField(max_length=15, null=True, blank=True)
    is_graduated = models.BooleanField(default=False)

    # Pre-calculated fields for high-performance NLP querying
    cumulative_gpa = models.FloatField(default=0.0)
    cumulative_backlogs = models.IntegerField(default=0)
    overall_attendance = models.FloatField(default=0.0)

    def recalculate_academic_metrics(self):
        """
        Single source of truth for student metrics.
        Called by signals and management commands.
        """
        from django.db.models import Avg, Sum
        
        # 1. Calculate Backlogs (Total across all verified semesters)
        valid_sem_nos = self.semester_set.values_list('semester_no', flat=True)
        self.cumulative_backlogs = self.summaries.filter(
            semester_no__in=valid_sem_nos
        ).aggregate(total=Sum('backlog_count'))['total'] or 0

        # 2. Calculate CGPA (Weighted average of SGPA by credits)
        # Assuming Semester model holds the actual credit info
        semester_data = self.semester_set.filter(acquired_credits__gt=0)
        total_points = sum(s.cgpa * s.acquired_credits for s in semester_data)
        total_credits = sum(s.acquired_credits for s in semester_data)
        self.cumulative_gpa = round(total_points / total_credits, 2) if total_credits > 0 else 0.0

        # 3. Overall Attendance (Current Semester / Active Period)
        attendance_data = self.periodattendance_set.aggregate(
            total=models.Count('id'),
            present=models.Count('id', filter=models.Q(status='PRESENT'))
        )
        if attendance_data['total'] > 0:
            self.overall_attendance = round((attendance_data['present'] / attendance_data['total']) * 100, 2)
        else:
            self.overall_attendance = 0.0

        self.save(update_fields=['cumulative_gpa', 'cumulative_backlogs', 'overall_attendance'])

    @property
    def current_semester(self):
        """
        Returns the student's latest semester object.
        """
        return self.semester_set.order_by("-semester_no").first()

    current_semester_no = models.IntegerField(default=1)

    @property
    def pursuing_year(self):
        """
        Returns the pursuing year based on the current_semester_no.
        """
        if self.is_graduated:
            return "Graduated"

        sem = self.current_semester_no
        
        if sem in [1, 2]:
            return "1st Year"
        elif sem in [3, 4]:
            return "2nd Year"
        elif sem in [5, 6]:
            return "3rd Year"
        elif sem in [7, 8]:
            return "4th Year"
        else:
            return "Completed"


    def __str__(self):
        return self.roll_no

class StudentSemesterSummary(models.Model):
    """
    Summary table for fast NLP querying.
    """
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE, related_name="summaries")
    semester_no = models.IntegerField()
    sgpa = models.FloatField(default=0.0)
    cgpa = models.FloatField(default=0.0)
    attendance_percentage = models.FloatField(default=0.0)
    backlog_count = models.IntegerField(default=0)
    last_updated = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("student", "semester_no")
        verbose_name_plural = "Student Semester Summaries"

    def __str__(self):
        return f"{self.student.roll_no} - Sem {self.semester_no} Summary"
class AcademicRecord(models.Model):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    attendance_percentage = models.FloatField()
    internal_marks = models.FloatField(default=0.0)
    mid_sem_marks = models.FloatField(default=0.0)
    previous_gpa = models.FloatField(default=0.0)
    engagement_score = models.FloatField(default=0.0)
    
    # New fields for updated bulk prediction
    previous_sgpa = models.FloatField(default=0.0)
    cgpa = models.FloatField(default=0.0)
    total_subjects = models.IntegerField(default=0)
    backlogs = models.IntegerField(default=0)
    total_credits = models.FloatField(default=0.0)
    acquired_credits = models.FloatField(default=0.0)
    latest_result = models.IntegerField(default=1, help_text="1 for Pass, 0 for Fail")

    def __str__(self):
        return self.student.roll_no
from django.db import models

from django.db import models


class StudentAcademicRisk(models.Model):
    RISK_CHOICES = [
        ("LOW", "Low"),
        ("MEDIUM", "Medium"),
        ("HIGH", "High"),
    ]

    student = models.OneToOneField(
        "students.StudentProfile",
        on_delete=models.CASCADE,
        related_name="academic_risk"
    )

    risk_level = models.CharField(
        max_length=10,
        choices=RISK_CHOICES
    )

    risk_score = models.FloatField(
        help_text="Normalized risk score (0 to 1)"
    )

    explanation = models.JSONField(
        null=True,
        blank=True,
        help_text="Explainable AI (SHAP) feature contributions"
    )

    last_updated = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Student Academic Risk"
        verbose_name_plural = "Student Academic Risks"
        ordering = ["-risk_score"]

    def __str__(self):
        return f"{self.student.roll_no} - {self.risk_level}"





from django.utils import timezone

class Attendance(models.Model):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    date = models.DateField(default=timezone.now)
    status = models.CharField(
        max_length=10,
        choices=(("PRESENT", "Present"), ("ABSENT", "Absent")),
        default="PRESENT"   # ✅ ADD THIS
    )

    class Meta:
        unique_together = ("student", "date")


class StudentSkill(models.Model):
    student = models.OneToOneField(StudentProfile, on_delete=models.CASCADE)
    skills = models.TextField(
        help_text="Comma-separated skills (e.g. Python, ML, SQL)"
    )

    def __str__(self):
        return f"{self.student.roll_no} Skills"
    
class Semester(models.Model):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    semester_no = models.IntegerField()
    cgpa = models.FloatField()

    actual_credits = models.FloatField()
    acquired_credits = models.FloatField()
    result = models.CharField(max_length=10)

    class Meta:
        unique_together = ("student", "semester_no")

    def __str__(self):
        return f"{self.student.roll_no} - Sem {self.semester_no}"



class SubjectMark(models.Model):
    semester = models.ForeignKey(Semester, on_delete=models.CASCADE)
    subject_name = models.CharField(max_length=100)
    grade = models.CharField(max_length=10)

    def __str__(self):
        return f"{self.subject_name} - {self.grade}"
from django.utils import timezone

from django.db import models
from django.utils import timezone

from django.db import models
from django.utils import timezone

class PeriodAttendance(models.Model):
    student = models.ForeignKey(
        "students.StudentProfile",
        on_delete=models.CASCADE
    )

    faculty = models.ForeignKey(
        "faculty.FacultyProfile",
        on_delete=models.CASCADE
    )

    date = models.DateField(default=timezone.now)

    period = models.IntegerField()  # 1 to 8

    status = models.CharField(
        max_length=10,
        choices=(("PRESENT", "Present"), ("ABSENT", "Absent"))
    )

    class Meta:
        unique_together = ("student", "faculty", "date", "period")

    def __str__(self):
        return (
            f"{self.student.roll_no} | "
            f"{self.faculty.user.first_name} | "
            f"{self.date} | P{self.period} | {self.status}"
        )
class Subject(models.Model):
    name = models.CharField(max_length=100)
    semester = models.IntegerField()

    def __str__(self):
        return f"{self.name} (Sem {self.semester})"
class MidMark(models.Model):
    student = models.ForeignKey(StudentProfile, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    semester = models.IntegerField()
    mid_no = models.IntegerField()  # 1 or 2

    actual_marks = models.IntegerField()
    gained_marks = models.IntegerField()
    actual_assignment = models.IntegerField()
    assignment_marks = models.IntegerField()
    actual_online = models.IntegerField()
    online_quiz = models.IntegerField()
    actual_internal = models.IntegerField()
    overall_internal = models.IntegerField()

    class Meta:
        unique_together = ("student", "subject", "mid_no")

    def __str__(self):
        return f"{self.student.roll_no} - {self.subject.name} - Mid {self.mid_no}"
