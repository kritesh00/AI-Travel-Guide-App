from uuid import UUID

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from api.db import close_db
from apps.places.models import Identification, Place
from apps.users.models import User
from services.tokens import decode_access_token

bearer = HTTPBearer(auto_error=False, description="Paste the access_token from /auth/verify-otp")
UNAUTHORIZED = HTTPException(401, "Not authenticated.", headers={"WWW-Authenticate": "Bearer"})


@close_db
def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> User:
    if creds is None:
        raise UNAUTHORIZED
    try:
        user_id = decode_access_token(creds.credentials)["sub"]
    except (jwt.PyJWTError, KeyError):
        raise UNAUTHORIZED
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        raise UNAUTHORIZED
    return user


@close_db
def get_user_place(place_id: UUID, user: User = Depends(get_current_user)) -> Place:
    """A place the current user has identified. Anything else is a 404."""
    owned = Identification.objects.filter(
        user=user, place_id=place_id, status=Identification.Status.COMPLETED
    ).exists()
    place = Place.objects.filter(pk=place_id).first() if owned else None
    if place is None:
        raise HTTPException(404, "Place not found.")
    return place
