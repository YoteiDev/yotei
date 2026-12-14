from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class InviteCreate(BaseModel):
    email: EmailStr
    role: str = "member"
    trip_id: str | None = None
    trip_role: str = "editor"


class InvitePublic(BaseModel):
    id: str
    email: str
    role: str
    status: str
    expires_at: str
    created_at: str


class InviteAccept(BaseModel):
    token: str
    name: str
    password: str
    default_currency: str = "EUR"


class BootstrapRequest(BaseModel):
    bootstrap_token: str
    instance_id: str
    email: EmailStr
    name: str
    password: str
    default_currency: str = "EUR"


class UserPrefs(BaseModel):
    selected_trip_id: str | None = None


class UserPublic(BaseModel):
    id: str
    email: str
    name: str
    status: str
    default_currency: str = "EUR"
    roles: dict[str, str]
