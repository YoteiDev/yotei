from pydantic import BaseModel, EmailStr


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    otp_code: str | None = None


class TwoFaStatus(BaseModel):
    enabled: bool


class TwoFaSetup(BaseModel):
    secret: str
    otpauth_url: str


class TwoFaEnable(BaseModel):
    code: str


class TwoFaDisable(BaseModel):
    code: str | None = None
    password: str | None = None


class PasskeyConfig(BaseModel):
    rp_id: str
    rp_name: str


class PasskeyRegisterRequest(BaseModel):
    challenge_id: str
    credential: dict


class PasskeyLoginOptionsRequest(BaseModel):
    email: EmailStr


class PasskeyLoginRequest(BaseModel):
    email: EmailStr
    challenge_id: str
    credential: dict


class PasskeyPublic(BaseModel):
    id: str
    created_at: str | None = None
    sign_count: int = 0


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
    home_tab: str | None = None
    theme: str | None = None


class UserPublic(BaseModel):
    id: str
    email: str
    name: str
    status: str
    default_currency: str = "EUR"
    roles: dict[str, str]
    avatar_url: str | None = None
    totp_enabled: bool = False


class UserCreate(BaseModel):
    email: EmailStr
    name: str
    password: str
    role: str = "member"


class UserAdminUpdate(BaseModel):
    role: str | None = None
    status: str | None = None


class UserAdminPublic(BaseModel):
    id: str
    email: str
    name: str
    status: str
    avatar_url: str | None = None
    role: str
    trips_count: int


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str
    password: str


class ProfileUpdate(BaseModel):
    name: str | None = None
    default_currency: str | None = None


class EmailChangeRequest(BaseModel):
    new_email: EmailStr
    password: str


class EmailChangeConfirm(BaseModel):
    token: str


class NotificationItem(BaseModel):
    id: str
    title: str
    body: str
    ntype: str = "info"
    data: dict = {}
    read: bool = False
    created_at: str


class UserSearchResult(BaseModel):
    id: str
    email: str
    name: str


class ServerConfig(BaseModel):
    mail_configured: bool
    oidc_enabled: bool


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


class NotificationPrefs(BaseModel):
    email: bool = True
    push: bool = True
    reminders: bool = True
    invites: bool = True
