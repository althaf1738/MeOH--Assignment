# Intranet Walkie-Talkie Communication Service

On-site manufacturing communication system with two workspaces:
- **Terminal**: operator phone/tablet page (latest-only view)
- **Controller**: control-room dashboard (latest + history + channel management)

Built with **FastAPI + WebSockets + SQLite + SQLAlchemy** for **LAN/intranet use**.

## Tech Stack

- Backend: FastAPI, WebSockets, SQLAlchemy, SQLite
- Frontend: Static HTML/CSS/JS served by FastAPI
- Storage:
  - SQLite DB: `backend/data/app.db`
  - Attachments: `backend/uploads/`

## Repository Structure

- `README.md`
- `requirements.txt`
- `Dockerfile`
- `docker-compose.yml`
- `backend/`
  - `main.py`
  - `auth.py`
  - `config.py`
  - `db.py`
  - `models.py`
  - `schemas.py`
  - `storage.py`
  - `websocket_manager.py`
  - `data/` (runtime DB)
  - `uploads/` (runtime files)
  - `static/`
    - `login.html`
    - `terminal.html`
    - `controller.html`
    - `shared.js`
    - `styles.css`

## Authentication Model

Single auth method is used everywhere:
- **HTTP-only cookie session** (`intranet_token`)

Used by:
- REST endpoints
- WebSocket `/ws`
- Attachment download/upload

## Features

- Realtime channel updates via WebSocket.
- Predefined channels seeded on first startup: `Line 1..Line 5`.
- Controller can create new channels.
- Messages are persisted in SQLite.
- `state_flag` rules:
  - `1` = last message from terminal
  - `0` = last message from controller/admin
  - `null` = no messages yet
- Terminal sees latest message only.
- Controller sees latest + paginated history.
- Attachment upload/view/download with validation:
  - Allowed: `image/png`, `image/jpeg`, `image/webp`, `video/mp4`
  - Max size: 25 MB
- Admin user management + channel ACL management.
- Audit log table for key privileged events.

## Run On Your Machine

### 1. Prerequisites

- Python `3.11+` (recommended `3.12`)
- `pip`
- Git

### 2. Clone

```bash
git clone <your-repo-url>
cd <repo-folder>
```

### 3. Create and Edit `.env`

Create `.env` in repo root:

```env
JWT_SECRET=change-this-to-a-strong-random-secret
ACCESS_TOKEN_MINUTES=480

DEFAULT_ADMIN_USERNAME=admin
DEFAULT_ADMIN_PASSWORD=

DEFAULT_CONTROLLER_USERNAME=controller
DEFAULT_CONTROLLER_PASSWORD=

DEFAULT_TERMINAL_USERNAME=terminal
DEFAULT_TERMINAL_PASSWORD=
```

Notes:
- You can add the password defaults that can used only for bootstrap seed users if users do not already exist.
- If DB already exists, changing `.env` does not auto-reset existing user passwords.
- If `.env` is missing, app falls back to default values from `backend/config.py`.

### 4. Create Virtual Environment and Install

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 5. Start Server

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Open in browser:
- `http://localhost:8000/login`

### 6. First Login

If DB is fresh, bootstrap users are created:
- admin
- controller
- terminal

Use your `.env` passwords for those accounts.

### 7. LAN Access (Phone/Tablet)

Find laptop LAN IP (macOS example):

```bash
ipconfig getifaddr en0
```

On phone/tablet (same Wi-Fi):
- `http://<laptop-ip>:8000/login`

Important:
- Use separate browser contexts for simultaneous terminal + controller sessions
  (example: Chrome + Safari, or normal + incognito), because cookie session is shared per browser profile.

## Docker Run

```bash
docker compose up --build
```

Then open:
- `http://localhost:8000/login`

## Clone From GitHub

For anyone using your repository, start with:

```bash
git clone <your-github-repo-url>
cd <repo-folder>
```

Then continue with environment setup and run steps in this README.

## API Summary

Auth:
- `POST /api/auth/login`
- `POST /api/auth/logout`
- `GET /api/auth/me`

Admin:
- `GET /api/admin/users`
- `POST /api/admin/users`
- `POST /api/admin/users/{user_id}/active`
- `POST /api/admin/users/{user_id}/reset-password`
- `GET /api/admin/audit`

Channels/messages:
- `GET /api/health`
- `GET /api/channels`
- `POST /api/channels` (controller/admin)
- `GET /api/channels/{channel_id}/latest`
- `GET /api/channels/{channel_id}/history?limit=50&cursor=<optional_id>` (controller/admin)

ACL (admin):
- `GET /api/channels/{channel_id}/acl`
- `POST /api/channels/{channel_id}/acl`

Attachments:
- `POST /api/channels/{channel_id}/attachments?role=terminal|controller|admin`
- `GET /api/attachments/{attachment_id}`

Pages:
- `GET /login`
- `GET /terminal`
- `GET /controller`

WebSocket:
- `WS /ws`

## WebSocket Payloads

Join first:

```json
{ "type": "join", "channel_id": 1, "role": "terminal" }
```

Send message:

```json
{ "type": "send_message", "channel_id": 1, "role": "terminal", "text": "Need help", "attachment_ids": [12] }
```

## Manual Acceptance Test Checklist

1. Open controller and terminal in separate browser contexts/devices.
2. Join same channel.
3. Send terminal message:
- controller receives instantly
- state becomes terminal (`state_flag=1`)
4. Send controller message:
- terminal receives instantly
- state becomes controller (`state_flag=0`)
5. Upload image and mp4; verify preview + download on opposite side.
6. Restart server; verify history persists in controller and terminal still sees latest-only.
7. As admin, test create user, disable/enable, reset password, ACL grant/revoke.

## Troubleshooting

### Login redirects back to `/login`

- Ensure URL is exactly one origin (example: always `http://localhost:8000`, not mixing `127.0.0.1` and `localhost`).
- Clear browser state for the site and login again.
- Restart server after code changes.

### Phone says WebSocket connection timeout

- Ensure phone and laptop are on same Wi-Fi LAN.
- Disable AP/client isolation in router if enabled.
- Check OS firewall allows incoming connections to Python/Terminal.
- Verify you can open `http://<laptop-ip>:8000/login` from phone.

### Changed `.env` password but login still old

- Existing DB users are not auto-overwritten.
- Either reset password in admin panel, or delete DB for fresh seed:

```bash
rm backend/data/app.db
```

## Design Notes

- SQLite selected for zero-dependency local deployment.
- Cookie-only auth chosen for safer media/download behavior.
- ACL table enforces per-channel access.
- Session table supports revocation/logout.

## Future Improvements

- HTTPS deployment with `secure=True` cookie.
- Refresh token rotation.
- Login rate limiting and lockout.
- Automated integration tests for REST/WS/auth/ACL.
- Dedicated admin page and richer audit filtering.
