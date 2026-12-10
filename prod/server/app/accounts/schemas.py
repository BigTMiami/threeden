"""What the API sends and receives about accounts and sessions."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.spaces.schemas import SpaceBrief

Client = Literal["web", "ios", "android"]


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    name: str
    bio: str = ""
    color: str | None = None
    photo_id: uuid.UUID | None = Field(
        default=None, description="Your profile photo: open it with GET /photos/{id}/link"
    )
    created_at: datetime


COLOR = r"^#[0-9A-Fa-f]{6}$"


class ProfileChanges(BaseModel):
    """PATCH /me: only what's sent changes. `color: null` lets the apps pick
    a color again; `photo_id: null` removes your photo."""

    name: str | None = Field(default=None, max_length=500)
    username: str | None = Field(default=None, max_length=100)
    bio: str | None = Field(default=None, max_length=1000)
    color: str | None = Field(default=None, pattern=COLOR, examples=["#3366CC"])
    photo_id: uuid.UUID | None = Field(
        default=None, description="A photo you uploaded (POST /me/photo/uploads), once it's done"
    )


class PhotoUploadIn(BaseModel):
    size: int = Field(ge=1, description="Bytes; at most 2 MB")
    type: str = Field(description="image/jpeg, image/png, image/webp or image/gif")


class PhotoUploadOut(BaseModel):
    """Send the picture to `url` as a form (POST, multipart/form-data): every
    one of `fields`, then the picture as `file`, last. Then POST
    /me/photo/{photo_id}/done, and save it with PATCH /me."""

    photo_id: uuid.UUID
    url: str
    fields: dict[str, str]
    expires_at: datetime


class SignUpIn(BaseModel):
    name: str = Field(max_length=500, examples=["Rosa Parks"])
    username: str = Field(max_length=100, examples=["rosa.parks"])
    email: str = Field(max_length=500, examples=["rosa@example.com"])
    password: str = Field(max_length=1000, examples=["correct horse battery"])
    client: Client = "web"
    device_name: str | None = Field(default=None, max_length=200)
    invite_code: str | None = Field(
        default=None,
        max_length=100,
        description="A group's invite link code: the new account joins that group. "
        "Required when the server's sign-up is invite-only (`signup` in /api/health).",
    )


class SignInIn(BaseModel):
    login: str = Field(max_length=500, description="Username or email", examples=["rosa.parks"])
    password: str = Field(max_length=1000, examples=["correct horse battery"])
    client: Client = "web"
    device_name: str | None = Field(default=None, max_length=200)


class SignedIn(BaseModel):
    account: AccountOut
    # Only for apps (client ios or android): keep it in the Keychain and send it
    # as "Authorization: Bearer <token>". The web gets an httpOnly cookie instead.
    token: str | None = None
    # Sign-up with an invite code: the group the new account is now in.
    joined: SpaceBrief | None = None


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    client: str
    device_name: str
    created_at: datetime
    last_used_at: datetime
    current: bool = False
