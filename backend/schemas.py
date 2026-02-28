from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthResponse(BaseModel):
    status: str


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=200)


class LoginResponse(BaseModel):
    token_type: str = "cookie"
    role: str
    username: str


class UserOut(ORMModel):
    id: int
    username: str
    role: str
    is_active: bool


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)
    role: str = Field(pattern="^(terminal|controller|admin)$")
    is_active: bool = True


class UserSetActiveRequest(BaseModel):
    is_active: bool


class UserResetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=200)


class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ChannelOut(ORMModel):
    id: int
    name: str
    created_at: datetime
    is_active: bool


class AttachmentOut(BaseModel):
    attachment_id: int
    name: str
    content_type: str
    size_bytes: int
    url: str


class MessageOut(BaseModel):
    id: int
    sender_role: str
    text: str | None
    created_at: datetime
    attachments: list[AttachmentOut]


class ChannelLatestOut(BaseModel):
    channel_id: int
    state_flag: int | None
    latest_message: MessageOut | None


class HistoryResponse(BaseModel):
    items: list[MessageOut]
    next_cursor: int | None


class ChannelAclOut(BaseModel):
    channel_id: int
    users: list[UserOut]


class ChannelAclUpdate(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    allow: bool


class JoinEvent(BaseModel):
    type: str
    channel_id: int
    role: str


class SendMessageEvent(BaseModel):
    type: str
    channel_id: int
    role: str
    text: str | None = None
    attachment_ids: list[int] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_payload(self):
        if self.text is not None:
            self.text = self.text.strip()
        if not self.text and not self.attachment_ids:
            raise ValueError("message cannot be empty without attachments")
        return self


class AuditLogOut(ORMModel):
    id: int
    actor_user_id: int | None
    action: str
    details: str | None
    target_user_id: int | None
    channel_id: int | None
    created_at: datetime
