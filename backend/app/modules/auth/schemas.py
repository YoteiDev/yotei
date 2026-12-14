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


class BootstrapRequest(BaseModel):
    bootstrap_token: str
    instance_id: str
    email: EmailStr
    name: str
    password: str


class UserPublic(BaseModel):
    id: str
    email: str
    name: str
    status: str
    roles: dict[str, str]
