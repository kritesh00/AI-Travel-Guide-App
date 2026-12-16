from django.conf import settings
from fastapi import APIRouter, HTTPException

from api.db import close_db
from api.schemas import SendOTPRequest, SendOTPResponse, TokenResponse, VerifyOTPRequest
from api.serializers import user_to_out
from services import otp
from services.tokens import create_access_token

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/send-otp", response_model=SendOTPResponse)
@close_db
def send_otp(body: SendOTPRequest):
    """Email a 6-digit code. Works for both login and first-time signup."""
    try:
        code = otp.send_otp(body.email)
    except otp.OTPError as exc:
        raise HTTPException(exc.status_code, str(exc))
    except Exception:
        raise HTTPException(502, "Could not send the email. Please try again.")
    return SendOTPResponse(
        message="A login code has been sent to your email.",
        dev_otp=code if settings.DEBUG_RETURN_OTP else None,
    )


@router.post("/verify-otp", response_model=TokenResponse)
@close_db
def verify_otp(body: VerifyOTPRequest):
    """Exchange the code for an access token. Creates the account on first login."""
    try:
        user, created = otp.verify_otp(body.email, body.code)
    except otp.OTPError as exc:
        raise HTTPException(exc.status_code, str(exc))
    return TokenResponse(access_token=create_access_token(user), is_new_user=created, user=user_to_out(user))
