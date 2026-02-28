from datetime import datetime
import json

from fastapi import Cookie, Depends, FastAPI, File, HTTPException, Query, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from .auth import create_access_token, decode_token, hash_password, random_jti, verify_password
from .config import (
    ACCESS_TOKEN_MINUTES,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    DEFAULT_CONTROLLER_PASSWORD,
    DEFAULT_CONTROLLER_USERNAME,
    DEFAULT_TERMINAL_PASSWORD,
    DEFAULT_TERMINAL_USERNAME,
    MAX_TEXT_LENGTH,
    SEED_CHANNELS,
    STATIC_DIR,
)
from .db import SessionLocal, engine
from .models import Attachment, AuditLog, Base, Channel, ChannelState, Message, SessionToken, User, UserChannelAccess
from .schemas import (
    AuditLogOut,
    ChannelAclOut,
    ChannelAclUpdate,
    ChannelCreate,
    ChannelLatestOut,
    ChannelOut,
    HealthResponse,
    HistoryResponse,
    JoinEvent,
    LoginRequest,
    LoginResponse,
    SendMessageEvent,
    UserCreateRequest,
    UserOut,
    UserResetPasswordRequest,
    UserSetActiveRequest,
)
from .storage import resolve_attachment_path, save_upload
from .websocket_manager import ConnectionManager

app = FastAPI(title="Intranet Walkie Talkie Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
manager = ConnectionManager()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _utcnow() -> datetime:
    return datetime.utcnow()


def log_audit(
    db: Session,
    action: str,
    actor_user_id: int | None = None,
    details: str | None = None,
    target_user_id: int | None = None,
    channel_id: int | None = None,
):
    db.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            details=details,
            target_user_id=target_user_id,
            channel_id=channel_id,
            created_at=_utcnow(),
        )
    )


def get_channel_or_404(db: Session, channel_id: int) -> Channel:
    channel = db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(status_code=404, detail="channel not found")
    return channel


def state_flag_from_role(role: str) -> int:
    return 1 if role == "terminal" else 0


def attachment_to_payload(att: Attachment) -> dict:
    return {
        "attachment_id": att.id,
        "name": att.original_name,
        "content_type": att.content_type,
        "size_bytes": att.size_bytes,
        "url": f"/api/attachments/{att.id}",
    }


def parse_attachments_json(attachments_json: str | None) -> list[dict]:
    if not attachments_json:
        return []
    try:
        parsed = json.loads(attachments_json)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def message_to_payload(message: Message | None) -> dict | None:
    if not message:
        return None
    return {
        "id": message.id,
        "sender_role": message.sender_role,
        "text": message.text,
        "created_at": message.created_at.isoformat(),
        "attachments": parse_attachments_json(message.attachments_json),
    }


def ensure_channel_state(db: Session, channel_id: int) -> ChannelState:
    state = db.get(ChannelState, channel_id)
    if state:
        return state
    state = ChannelState(channel_id=channel_id, state_flag=None, updated_at=_utcnow())
    db.add(state)
    db.flush()
    return state


def latest_message_for_channel(db: Session, channel_id: int) -> Message | None:
    stmt = select(Message).where(Message.channel_id == channel_id).order_by(desc(Message.id)).limit(1)
    return db.execute(stmt).scalar_one_or_none()


def build_user_claim_channels(db: Session, user: User) -> list[int]:
    if user.role == "admin":
        rows = db.execute(select(Channel.id).where(Channel.is_active.is_(True))).all()
        return [r[0] for r in rows]
    rows = db.execute(select(UserChannelAccess.channel_id).where(UserChannelAccess.user_id == user.id)).all()
    return [r[0] for r in rows]


def user_has_channel_access(db: Session, user: User, channel_id: int) -> bool:
    if user.role == "admin":
        return True
    row = db.execute(
        select(UserChannelAccess).where(
            UserChannelAccess.user_id == user.id,
            UserChannelAccess.channel_id == channel_id,
        )
    ).scalar_one_or_none()
    return row is not None


def require_role(user: User, roles: set[str]):
    if user.role not in roles:
        raise HTTPException(status_code=403, detail="forbidden: role not allowed")


def get_user_from_token(db: Session, token: str) -> User:
    payload = decode_token(token)
    user_id = int(payload.get("sub", "0"))
    jti = payload.get("jti")
    if not jti:
        raise HTTPException(status_code=401, detail="invalid token session")

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="user not found or inactive")

    session = db.get(SessionToken, jti)
    if not session or session.user_id != user.id or session.revoked:
        raise HTTPException(status_code=401, detail="invalid or revoked session")
    if session.expires_at < _utcnow():
        raise HTTPException(status_code=401, detail="session expired")
    return user


def get_current_user(
    intranet_token: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User:
    if not intranet_token:
        raise HTTPException(status_code=401, detail="missing auth cookie")
    return get_user_from_token(db, intranet_token)


def ensure_channel_authorized(db: Session, user: User, channel_id: int):
    get_channel_or_404(db, channel_id)
    if not user_has_channel_access(db, user, channel_id):
        raise HTTPException(status_code=403, detail="forbidden: no access to channel")


def seed_default_users_and_acl(db: Session):
    defaults = [
        (DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD, "admin"),
        (DEFAULT_CONTROLLER_USERNAME, DEFAULT_CONTROLLER_PASSWORD, "controller"),
        (DEFAULT_TERMINAL_USERNAME, DEFAULT_TERMINAL_PASSWORD, "terminal"),
    ]

    for username, password, role in defaults:
        existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
        if not existing:
            db.add(
                User(
                    username=username,
                    password_hash=hash_password(password),
                    role=role,
                    is_active=True,
                    created_at=_utcnow(),
                )
            )
    db.flush()

    channels = db.execute(select(Channel).where(Channel.is_active.is_(True))).scalars().all()
    users = db.execute(select(User).where(User.role.in_(["terminal", "controller"]))).scalars().all()
    for u in users:
        for ch in channels:
            granted = db.execute(
                select(UserChannelAccess).where(
                    UserChannelAccess.user_id == u.id,
                    UserChannelAccess.channel_id == ch.id,
                )
            ).scalar_one_or_none()
            if not granted:
                db.add(UserChannelAccess(user_id=u.id, channel_id=ch.id, created_at=_utcnow()))


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    with SessionLocal.begin() as db:
        for name in SEED_CHANNELS:
            existing = db.execute(select(Channel).where(Channel.name == name)).scalar_one_or_none()
            if not existing:
                channel = Channel(name=name, is_active=True, created_at=_utcnow())
                db.add(channel)
                db.flush()
                db.add(ChannelState(channel_id=channel.id, state_flag=None, updated_at=_utcnow()))
        seed_default_users_and_acl(db)


@app.get("/api/health", response_model=HealthResponse)
def health():
    return {"status": "ok"}


@app.post("/api/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.username == payload.username.strip())).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash) or not user.is_active:
        raise HTTPException(status_code=401, detail="invalid credentials")

    channels = build_user_claim_channels(db, user)
    jti = random_jti()
    token, exp = create_access_token(user.id, user.username, user.role, channels, jti)
    db.add(SessionToken(jti=jti, user_id=user.id, issued_at=_utcnow(), expires_at=exp, revoked=False))
    log_audit(db, action="auth_login", actor_user_id=user.id)
    db.commit()

    response.set_cookie(
        key="intranet_token",
        value=token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=ACCESS_TOKEN_MINUTES * 60,
        path="/",
    )
    return {"token_type": "cookie", "role": user.role, "username": user.username}


@app.post("/api/auth/logout")
def logout(
    response: Response,
    intranet_token: str | None = Cookie(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if intranet_token:
        payload = decode_token(intranet_token)
        jti = payload.get("jti")
        session = db.get(SessionToken, jti)
        if session and session.user_id == user.id:
            session.revoked = True
    log_audit(db, action="auth_logout", actor_user_id=user.id)
    db.commit()
    response.delete_cookie("intranet_token", path="/")
    return {"status": "logged_out"}


@app.get("/api/auth/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@app.get("/api/admin/users", response_model=list[UserOut])
def list_users(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_role(user, {"admin"})
    return db.execute(select(User).order_by(User.username.asc())).scalars().all()


@app.post("/api/admin/users", response_model=UserOut)
def create_user(payload: UserCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_role(user, {"admin"})
    username = payload.username.strip()
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="username already exists")

    new_user = User(
        username=username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
        created_at=_utcnow(),
    )
    db.add(new_user)
    db.flush()

    if new_user.role in {"terminal", "controller"}:
        for ch in db.execute(select(Channel).where(Channel.is_active.is_(True))).scalars().all():
            db.add(UserChannelAccess(user_id=new_user.id, channel_id=ch.id, created_at=_utcnow()))

    log_audit(db, action="user_create", actor_user_id=user.id, target_user_id=new_user.id, details=f"role={new_user.role}")
    db.commit()
    db.refresh(new_user)
    return new_user


@app.post("/api/admin/users/{user_id}/active", response_model=UserOut)
def set_user_active(
    user_id: int,
    payload: UserSetActiveRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_role(user, {"admin"})
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="user not found")

    target.is_active = payload.is_active
    if not payload.is_active:
        sessions = db.execute(select(SessionToken).where(SessionToken.user_id == target.id, SessionToken.revoked.is_(False))).scalars().all()
        for s in sessions:
            s.revoked = True
    action = "user_enable" if payload.is_active else "user_disable"
    log_audit(db, action=action, actor_user_id=user.id, target_user_id=target.id)
    db.commit()
    db.refresh(target)
    return target


@app.post("/api/admin/users/{user_id}/reset-password", response_model=UserOut)
def reset_user_password(
    user_id: int,
    payload: UserResetPasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_role(user, {"admin"})
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="user not found")

    target.password_hash = hash_password(payload.new_password)
    sessions = db.execute(select(SessionToken).where(SessionToken.user_id == target.id, SessionToken.revoked.is_(False))).scalars().all()
    for s in sessions:
        s.revoked = True
    log_audit(db, action="user_reset_password", actor_user_id=user.id, target_user_id=target.id)
    db.commit()
    db.refresh(target)
    return target


@app.get("/api/admin/audit", response_model=list[AuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_role(user, {"admin"})
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    return db.execute(stmt).scalars().all()


@app.get("/api/channels", response_model=list[ChannelOut])
def list_channels(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == "admin":
        stmt = select(Channel).where(Channel.is_active.is_(True)).order_by(Channel.id.asc())
    else:
        stmt = (
            select(Channel)
            .join(UserChannelAccess, UserChannelAccess.channel_id == Channel.id)
            .where(Channel.is_active.is_(True), UserChannelAccess.user_id == user.id)
            .order_by(Channel.id.asc())
        )
    return db.execute(stmt).scalars().all()


@app.post("/api/channels", response_model=ChannelOut)
def create_channel(payload: ChannelCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_role(user, {"controller", "admin"})
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="channel name cannot be empty")

    existing = db.execute(select(Channel).where(Channel.name == name)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="channel already exists")

    channel = Channel(name=name, is_active=True, created_at=_utcnow())
    db.add(channel)
    db.flush()
    db.add(ChannelState(channel_id=channel.id, state_flag=None, updated_at=_utcnow()))

    for target_user in db.execute(select(User).where(User.role.in_(["terminal", "controller"]), User.is_active.is_(True))).scalars().all():
        db.add(UserChannelAccess(user_id=target_user.id, channel_id=channel.id, created_at=_utcnow()))

    log_audit(db, action="channel_create", actor_user_id=user.id, channel_id=channel.id, details=name)
    db.commit()
    db.refresh(channel)
    return channel


@app.get("/api/channels/{channel_id}/latest", response_model=ChannelLatestOut)
def get_latest(channel_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ensure_channel_authorized(db, user, channel_id)
    state = ensure_channel_state(db, channel_id)
    message = latest_message_for_channel(db, channel_id)
    return {"channel_id": channel_id, "state_flag": state.state_flag, "latest_message": message_to_payload(message)}


@app.get("/api/channels/{channel_id}/history", response_model=HistoryResponse)
def get_history(
    channel_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_role(user, {"controller", "admin"})
    ensure_channel_authorized(db, user, channel_id)

    stmt = select(Message).where(Message.channel_id == channel_id)
    if cursor:
        stmt = stmt.where(Message.id < cursor)
    stmt = stmt.order_by(Message.id.desc()).limit(limit + 1)

    rows = db.execute(stmt).scalars().all()
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = items[-1].id if has_more and items else None

    return {"items": [message_to_payload(msg) for msg in items], "next_cursor": next_cursor}


@app.get("/api/channels/{channel_id}/acl", response_model=ChannelAclOut)
def get_channel_acl(channel_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_role(user, {"admin"})
    get_channel_or_404(db, channel_id)
    rows = (
        db.execute(
            select(User)
            .join(UserChannelAccess, UserChannelAccess.user_id == User.id)
            .where(UserChannelAccess.channel_id == channel_id)
            .order_by(User.username.asc())
        )
        .scalars()
        .all()
    )
    return {"channel_id": channel_id, "users": rows}


@app.post("/api/channels/{channel_id}/acl", response_model=ChannelAclOut)
def update_channel_acl(
    channel_id: int,
    payload: ChannelAclUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_role(user, {"admin"})
    get_channel_or_404(db, channel_id)

    target = db.execute(select(User).where(User.username == payload.username.strip())).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="target user not found")
    if target.role == "admin":
        raise HTTPException(status_code=400, detail="admin has implicit access to all channels")

    existing = db.execute(
        select(UserChannelAccess).where(
            UserChannelAccess.user_id == target.id,
            UserChannelAccess.channel_id == channel_id,
        )
    ).scalar_one_or_none()

    if payload.allow and not existing:
        db.add(UserChannelAccess(user_id=target.id, channel_id=channel_id, created_at=_utcnow()))
    if not payload.allow and existing:
        db.delete(existing)

    log_audit(
        db,
        action="acl_grant" if payload.allow else "acl_revoke",
        actor_user_id=user.id,
        target_user_id=target.id,
        channel_id=channel_id,
    )
    db.commit()

    rows = (
        db.execute(
            select(User)
            .join(UserChannelAccess, UserChannelAccess.user_id == User.id)
            .where(UserChannelAccess.channel_id == channel_id)
            .order_by(User.username.asc())
        )
        .scalars()
        .all()
    )
    return {"channel_id": channel_id, "users": rows}


@app.post("/api/channels/{channel_id}/attachments")
async def upload_attachment(
    channel_id: int,
    role: str = Query(..., pattern="^(terminal|controller|admin)$"),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if role != user.role:
        raise HTTPException(status_code=403, detail="forbidden: role mismatch")
    ensure_channel_authorized(db, user, channel_id)

    stored_name, size_bytes = await save_upload(file)
    attachment = Attachment(
        channel_id=channel_id,
        uploader_role=role,
        original_name=file.filename or "attachment",
        stored_name=stored_name,
        content_type=file.content_type or "application/octet-stream",
        size_bytes=size_bytes,
        created_at=_utcnow(),
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment_to_payload(attachment)


@app.get("/api/attachments/{attachment_id}")
def get_attachment(attachment_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    attachment = db.get(Attachment, attachment_id)
    if not attachment:
        raise HTTPException(status_code=404, detail="attachment not found")
    ensure_channel_authorized(db, user, attachment.channel_id)

    path = resolve_attachment_path(attachment.stored_name)
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="stored file missing")

    return FileResponse(path=path, media_type=attachment.content_type, filename=attachment.original_name)


@app.get("/")
def root_page():
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/login")
def login_page():
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/terminal")
def terminal_page():
    return FileResponse(STATIC_DIR / "terminal.html")


@app.get("/controller")
def controller_page():
    return FileResponse(STATIC_DIR / "controller.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()

    joined_channel: int | None = None
    joined_user_id: int | None = None
    joined_role: str | None = None

    def err(msg: str) -> dict:
        return {"type": "error", "message": msg}

    try:
        while True:
            payload = await websocket.receive_json()
            event_type = payload.get("type")

            if event_type == "join":
                try:
                    join_event = JoinEvent(**payload)
                except Exception as ex:
                    await websocket.send_json(err(f"invalid join payload: {ex}"))
                    continue

                ws_token = websocket.cookies.get("intranet_token")
                if not ws_token:
                    await websocket.send_json(err("missing auth cookie"))
                    continue

                claims = decode_token(ws_token)
                token_role = claims.get("role")
                token_user_id = int(claims.get("sub", "0"))

                if token_role not in {"terminal", "controller", "admin"}:
                    await websocket.send_json(err("invalid role claim"))
                    continue
                if join_event.role != token_role:
                    await websocket.send_json(err("role spoofing detected"))
                    continue

                with SessionLocal() as db:
                    user = db.get(User, token_user_id)
                    if not user or not user.is_active:
                        await websocket.send_json(err("invalid user"))
                        continue
                    session = db.get(SessionToken, claims.get("jti", ""))
                    if not session or session.user_id != user.id or session.revoked or session.expires_at < _utcnow():
                        await websocket.send_json(err("invalid websocket session"))
                        continue
                    channel = db.get(Channel, join_event.channel_id)
                    if not channel:
                        await websocket.send_json(err("channel not found"))
                        continue
                    if not user_has_channel_access(db, user, join_event.channel_id):
                        await websocket.send_json(err("channel access denied"))
                        continue

                if joined_channel is not None:
                    manager.leave(joined_channel, websocket)
                joined_channel = join_event.channel_id
                joined_role = token_role
                joined_user_id = token_user_id
                manager.join(joined_channel, websocket)
                await websocket.send_json({"type": "joined", "channel_id": joined_channel})
                continue

            if event_type == "send_message":
                if joined_channel is None or joined_role is None or joined_user_id is None:
                    await websocket.send_json(err("join required before sending messages"))
                    continue

                try:
                    send_event = SendMessageEvent(**payload)
                except Exception as ex:
                    await websocket.send_json(err(f"invalid message payload: {ex}"))
                    continue

                if send_event.channel_id != joined_channel:
                    await websocket.send_json(err("can only send on joined channel"))
                    continue
                if send_event.role != joined_role:
                    await websocket.send_json(err("role mismatch for this connection"))
                    continue

                text = send_event.text.strip() if send_event.text else None
                if text and len(text) > MAX_TEXT_LENGTH:
                    await websocket.send_json(err("text exceeds max length 2000"))
                    continue

                with SessionLocal.begin() as db:
                    user = db.get(User, joined_user_id)
                    if not user or not user.is_active:
                        await websocket.send_json(err("invalid user"))
                        continue
                    if not user_has_channel_access(db, user, send_event.channel_id):
                        await websocket.send_json(err("channel access denied"))
                        continue

                    attachments_payload = []
                    if send_event.attachment_ids:
                        stmt = select(Attachment).where(Attachment.id.in_(send_event.attachment_ids))
                        atts = db.execute(stmt).scalars().all()
                        found_ids = {a.id for a in atts}
                        requested_ids = set(send_event.attachment_ids)
                        if found_ids != requested_ids:
                            await websocket.send_json(err("invalid attachment ids"))
                            continue
                        for att in atts:
                            if att.channel_id != send_event.channel_id:
                                await websocket.send_json(err("attachments must belong to same channel"))
                                break
                            attachments_payload.append(attachment_to_payload(att))
                        if len(attachments_payload) != len(send_event.attachment_ids):
                            continue

                    if not text and not attachments_payload:
                        await websocket.send_json(err("message cannot be empty"))
                        continue

                    sender_role = "controller" if joined_role == "admin" else joined_role
                    message = Message(
                        channel_id=send_event.channel_id,
                        sender_role=sender_role,
                        text=text,
                        created_at=_utcnow(),
                        attachments_json=json.dumps(attachments_payload),
                    )
                    db.add(message)
                    db.flush()

                    state = ensure_channel_state(db, send_event.channel_id)
                    state.state_flag = state_flag_from_role(sender_role)
                    state.updated_at = _utcnow()

                    channel_update = {
                        "type": "channel_update",
                        "channel_id": send_event.channel_id,
                        "state_flag": state.state_flag,
                        "message": {
                            "id": message.id,
                            "sender_role": message.sender_role,
                            "text": message.text,
                            "created_at": message.created_at.isoformat(),
                            "attachments": attachments_payload,
                        },
                    }

                await manager.broadcast_channel(send_event.channel_id, channel_update)
                continue

            await websocket.send_json(err("unknown event type"))

    except WebSocketDisconnect:
        if joined_channel is not None:
            manager.leave(joined_channel, websocket)
    except Exception:
        if joined_channel is not None:
            manager.leave(joined_channel, websocket)
        try:
            await websocket.close()
        except Exception:
            pass
