import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.users.models import OTPCode, User


class OTPError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _hash(email: str, code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def send_otp(email: str) -> str:
    """Create a 6-digit code, store only its hash, email it. Returns the code (for dev mode)."""
    email = normalize_email(email)
    cutoff = timezone.now() - timedelta(seconds=settings.OTP_RESEND_SECONDS)
    if settings.OTP_RESEND_SECONDS and OTPCode.objects.filter(email=email, created_at__gt=cutoff).exists():
        raise OTPError("Please wait a moment before requesting another code.", 429)

    code = f"{secrets.randbelow(10**6):06d}"
    OTPCode.objects.create(
        email=email,
        code_hash=_hash(email, code),
        expires_at=timezone.now() + timedelta(minutes=settings.OTP_TTL_MINUTES),
    )
    send_mail(
        subject="Your AI Travel Guide login code",
        message=f"Your login code is {code}. It expires in {settings.OTP_TTL_MINUTES} minutes.",
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
    )
    return code


def verify_otp(email: str, code: str) -> tuple[User, bool]:
    """Check the code. Creates the user on first login. Returns (user, created)."""
    email = normalize_email(email)
    otp = (
        OTPCode.objects.filter(email=email, used_at__isnull=True, expires_at__gt=timezone.now())
        .order_by("-created_at")
        .first()
    )
    if otp is None:
        raise OTPError("Invalid or expired code.", 400)
    if otp.attempts >= settings.OTP_MAX_ATTEMPTS:
        raise OTPError("Too many attempts. Request a new code.", 429)

    otp.attempts += 1
    otp.save(update_fields=["attempts"])
    if not hmac.compare_digest(otp.code_hash, _hash(email, code.strip())):
        raise OTPError("Invalid or expired code.", 400)

    otp.used_at = timezone.now()
    otp.save(update_fields=["used_at"])

    user = User.objects.filter(email=email).first()
    created = user is None
    if created:
        user = User.objects.create_user(email=email)
    return user, created
