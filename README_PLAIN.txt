Intranet Walkie Talkie Communication Service (Plain README)

Purpose
This application is an on-site intranet communication system for manufacturing operations.
It provides two interfaces:
- Terminal: for operators (phone/tablet/edge endpoint)
- Controller: for control room

Communication is channel-based and realtime using WebSockets.


How to Run on a New Machine

1) Prerequisites
- Python 3.11+ (3.12 recommended)
- pip

2) Get the project
- Copy project folder or clone repository

Git clone example:
git clone <github-repo-url>
cd <repo-folder>

3) Configure environment (optional but recommended)

Important behavior:
- If .env is present, those values are used.
- If .env is missing, fallback defaults from backend/config.py are used.

4) Create virtual environment and install dependencies
macOS/Linux:
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

Windows PowerShell:
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt

5) Start server
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload

6) Open pages
- Login: http://localhost:8000/login
- Controller: http://localhost:8000/controller
- Terminal: http://localhost:8000/terminal

7) LAN access from phone/tablet
- Find laptop LAN IP (example macOS): ipconfig getifaddr en0
- Open on phone/tablet (same Wi-Fi): http://<laptop-ip>:8000/login


Default Bootstrap Users (fresh DB only)
- admin (role admin)
- controller (role controller)
- terminal (role terminal)
Passwords come from .env if provided; otherwise config defaults are used.

Note:
If database already exists, changing .env does not automatically reset existing user passwords.
Use admin reset-password functionality or recreate DB.


How Authentication Works
- Single auth method: HTTP-only cookie session named intranet_token
- Login sets cookie
- Logout revokes session and clears cookie
- REST endpoints, WebSocket join/send, and attachment access all use this cookie


Key Functional Behavior
- Predefined channels are seeded at first startup (Line 1 to Line 5)
- Controller can create additional channels
- Messages are stored in SQLite
- state_flag per channel:
  - 1 if last message is from terminal
  - 0 if last message is from controller/admin
- Terminal sees latest only
- Controller sees latest plus paginated history
- Attachments are stored on disk and metadata in SQLite


Acceptance Test Flow (manual)
1) Open controller in one browser context and terminal in another context/device
2) Login on both
3) Join same channel
4) Send terminal message and verify controller gets realtime update and state_flag becomes 1
5) Send controller message and verify terminal gets realtime update and state_flag becomes 0
6) Upload image/video and verify preview/download on opposite side
7) Restart server and verify persistence (controller history and terminal latest-only behavior)


Important Operational Notes
- Because cookie auth is used, one browser profile has one active login session.
  Use different browser profiles/incognito/another browser for simultaneous controller + terminal sessions.
- For phone connection issues, verify same LAN, firewall allowances, and no AP/client isolation in router.


Key Design Decisions and Trade-offs
1) SQLite for persistence
Decision:
Use SQLite for local intranet deployment simplicity.
Trade-off:
Great for single-node local deployments, limited for high-concurrency distributed scale.

2) Cookie-only auth
Decision:
Use one secure auth path for all requests, including media/download and WebSocket.
Trade-off:
Safer and simpler than URL tokens, but one active user per browser profile.

3) Channel ACL model
Decision:
Use explicit user_channel_access table to enforce per-channel authorization.
Trade-off:
Clear and auditable, but needs admin management overhead.

4) Denormalized message attachments_json
Decision:
Store message attachment payload in message row for quick latest/history responses.
Trade-off:
Faster reads and simpler UI payloads, but duplicates some metadata relative to attachments table.

5) In-memory WebSocket channel map
Decision:
Track active channel connections in memory.
Trade-off:
Low-latency and simple for one process, not cluster-ready without shared pub/sub.


What to Improve With More Time
1) Security hardening
- Enable HTTPS and secure cookies in deployment
- Add login rate limiting and lockout
- Add optional MFA for admin accounts

2) Session architecture
- Add refresh token rotation and inactivity timeout
- Add centralized session monitoring UI

3) Testing
- Add automated integration tests for REST, WebSocket, ACL, and attachment flows
- Add regression tests for login and channel authorization

4) Reliability and scale
- Move from SQLite to Postgres for multi-user scale
- Add Redis pub/sub for multi-process WebSocket broadcasting

5) Admin UX
- Separate dedicated admin page
- Better ACL management UX with filtering and bulk operations
- Rich audit search/filter/export

6) Sensor integration path
- Add device-friendly auth mode for non-browser sensors
- Provide official sensor client examples (Python/Node/C)
