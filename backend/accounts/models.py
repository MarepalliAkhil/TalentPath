import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models

from core.fields import EncryptedTextField


class Role(models.TextChoices):
    CANDIDATE = "candidate", "Candidate"
    RECRUITER = "recruiter", "Recruiter"
    MANAGER = "manager", "Manager"
    EMPLOYEE = "employee", "Employee"
    HR = "hr", "HR"
    ADMIN = "admin", "Admin"


class LifecycleStatus(models.TextChoices):
    """Where a person is in their journey (Prompt 8). One person, one record: the role says what they
    may do (permissions), the lifecycle status says where they are."""

    APPLIED = "applied", "Applied"
    SCREENED = "screened", "Screened"
    INTERVIEW = "interview", "Interview"
    OFFER = "offer", "Offer"
    HIRED = "hired", "Hired"
    ONBOARDING = "onboarding", "Onboarding"
    ACTIVE = "active", "Active employee"
    EXITED = "exited", "Exited"


# Roles an admin can give (D-80): never candidate (people register) and never admin
# (created only with the bootstrap_admin command).
STAFF_ROLES = (Role.RECRUITER, Role.MANAGER, Role.EMPLOYEE, Role.HR)


class UserManager(BaseUserManager):
    def get_by_natural_key(self, username):
        return self.get(email__iexact=(username or "").strip())

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required.")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user


class User(AbstractBaseUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    full_name = models.CharField(max_length=120)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CANDIDATE, db_index=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    lifecycle_status = models.CharField(
        max_length=12, choices=LifecycleStatus.choices, default=LifecycleStatus.APPLIED, db_index=True
    )
    lifecycle_changed_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        ordering = ["full_name"]

    def __str__(self) -> str:
        return f"{self.full_name} ({self.role})"


class Profile(models.Model):
    """Personal data. Phone and address are encrypted at rest."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    headline = models.CharField(max_length=160, blank=True, default="")
    location_text = models.CharField(max_length=120, blank=True, default="")
    phone = EncryptedTextField(blank=True, default="")
    phone_bidx = models.CharField(max_length=64, blank=True, default="", db_index=True)
    address = EncryptedTextField(blank=True, default="")
    # Prompt 1 (D-81, D-82). Date of birth is a locked field: set once by the person, then only
    # an admin can change it (audited, with a reason). Stored encrypted as YYYY-MM-DD.
    date_of_birth = EncryptedTextField(blank=True, default="")
    # Profile photo (compressed and encrypted like every file). Never shown to the fit scorer
    # or on application screens.
    photo = models.ForeignKey(
        "files.StoredFile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    linkedin_url = models.CharField(max_length=200, blank=True, default="")
    github_url = models.CharField(max_length=200, blank=True, default="")
    portfolio_url = models.CharField(max_length=200, blank=True, default="")
    # Skill names the person lists (pre-filled from the resume at registration).
    skills = models.JSONField(default=list, blank=True)
    # JSON lists, encrypted: [{"qualification", "college", "branch", "year", "score"}] and
    # [{"company", "title", "start", "end", "responsibilities"}].
    education = EncryptedTextField(blank=True, default="")
    experience = EncryptedTextField(blank=True, default="")
    # {"applications": true, "interviews": true, ...}; missing keys mean "on".
    notification_prefs = models.JSONField(default=dict, blank=True)
    # D-182: small per-person UI choices kept on the server, e.g. {"extension_card_dismissed": true}.
    ui_state = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Profile of {self.user_id}"


class TourStatus(models.TextChoices):
    COMPLETED = "completed", "Finished"
    SKIPPED = "skipped", "Skipped"


class TourState(models.Model):
    """Whether a person has seen HIRA's guided tour for their role (Prompt 4). One row per user and role,
    so a person who changes role (a candidate who becomes an employee) is offered the new role's tour."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tours")
    role = models.CharField(max_length=20)
    status = models.CharField(max_length=10, choices=TourStatus.choices)
    step = models.PositiveSmallIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "role"], name="uniq_tour_per_role")]


class TokenPurpose(models.TextChoices):
    RESET = "reset", "Password reset"
    INVITE = "invite", "Staff invite"


class PasswordToken(models.Model):
    """A single-use link to choose a password (Prompt 5): forgot password (30 minutes) and staff
    invites. Only the SHA-256 of the token is stored, so a database copy cannot be used to reset
    anyone's password."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="password_tokens")
    purpose = models.CharField(max_length=10, choices=TokenPurpose.choices, default=TokenPurpose.RESET)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "purpose"], name="pwtoken_user_purpose")]


class PersonExit(models.Model):
    """An exit recorded by HR (Prompt 8). The reason is encrypted; the person's records all stay."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="exit_record")
    exit_date = models.DateField()
    reason = EncryptedTextField(blank=True, default="")
    previous_status = models.CharField(max_length=12, blank=True, default="")
    recorded_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class HiringRecordGrant(models.Model):
    """HR lets one person (for example the employee's manager) read the recruiter-only part of someone's
    hiring record: screening scores, rejection notes, scorecard comments (Prompt 8). Audited, expires."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    person = models.ForeignKey(User, on_delete=models.CASCADE, related_name="hiring_record_grants")
    grantee = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField(max_length=300)
    granted_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["person", "grantee"], name="hiring_grant_person_grantee")]
