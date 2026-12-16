from fastapi import APIRouter, Depends

from api.db import close_db
from api.deps import get_current_user
from api.schemas import UpdateProfileRequest, UserOut
from api.serializers import user_to_out
from apps.users.models import User

router = APIRouter(prefix="/user", tags=["User"])


@router.get("/profile", response_model=UserOut)
@close_db
def get_profile(user: User = Depends(get_current_user)):
    return user_to_out(user)


@router.put("/profile", response_model=UserOut)
@close_db
def update_profile(body: UpdateProfileRequest, user: User = Depends(get_current_user)):
    user.name = body.name.strip()
    user.save(update_fields=["name"])
    return user_to_out(user)
