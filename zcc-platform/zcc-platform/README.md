# ZCC Event Platform — Backend Pilot

Production-shaped Flask backend for the Zion Christian Church event registration system. This is a **working pilot** — everything is tested end-to-end — but not yet production-hardened (see checklist below).

---

## 🚀 Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run the server
python run.py

# 3. Open in browser
#    User portal:  http://localhost:5000
#    Admin portal: http://localhost:5000/admin
```

**Default admin login:** `admin` / `zcc2025`
**Default operator login:** `operator` / `operator2025`

---

## 🧪 Test It

The pilot ships with a comprehensive test suite that exercises every endpoint, validation rule, and permission boundary.

```bash
python tests/test_pilot.py
```

You should see **~70 green check marks** and `✅ ALL TESTS PASSED`.

To seed 20 realistic test registrations for manual UI testing:

```bash
python run.py --seed
```

---

## 📁 Project Structure

```
zcc-platform/
├── run.py                    # Main entry point
├── requirements.txt          # Python dependencies
├── .env.example              # Environment variable template
├── .gitignore
├── README.md
│
├── backend/                  # Backend package
│   ├── __init__.py
│   ├── app.py                # Flask app factory + all routes
│   ├── config.py             # Environment-based config
│   ├── database.py           # Schema, connections, seed data
│   ├── validators.py         # SA ID (Luhn), phone, email validation
│   └── rate_limit.py         # In-memory rate limiter
│
├── static/                   # Frontend (served by Flask)
│   ├── user.html             # Public registration portal
│   └── admin.html            # Admin management console
│
└── tests/
    └── test_pilot.py         # End-to-end test suite (~70 assertions)
```

---

## 🏗️ What's in the Pilot

### Features ✅
- **Public registration** with full SA ID validation (Luhn checksum)
- **Unique QR codes** generated per registration (format: `ZCC-XXXXXX-XXXXX`)
- **Duplicate prevention** (one ID per event)
- **Event capacity enforcement**
- **Admin authentication** (sessions, role-based access)
- **Dashboard statistics** (region, role, time series, check-in rate)
- **Search & filter** across all registrations
- **Gate check-in** with duplicate detection
- **CSV export** of all registrations
- **Event CRUD** (create, edit, activate, close)
- **Audit log** (every privileged action recorded)
- **Rate limiting** on registration & login endpoints
- **Health check** endpoint for monitoring
- **Request logging** with timing & IP

### Security hardening ✅
- Session cookies: HTTPOnly, SameSite=Lax
- Role separation: `admin` (full) vs `operator` (view + check-in only)
- Input validation & sanitization (including control character stripping)
- Rate limits on public-facing endpoints
- Failed login logging
- Parameterized SQL (no injection possible)
- Audit trail for all admin actions

---

## 🔌 API Reference

### Public Endpoints
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Service health check |
| GET | `/api/events/active` | Current active event |
| POST | `/api/register` | Register (rate-limited 5/min) |
| GET | `/api/registration/<uid>` | Lookup own registration (masked) |

### Admin Authentication
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/admin/login` | Authenticate (rate-limited 10/min) |
| POST | `/api/admin/logout` | End session |
| GET | `/api/admin/me` | Current session info |

### Admin Operations *(requires login)*
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/admin/stats` | Dashboard metrics |
| GET | `/api/admin/registrations` | List with filters |
| GET | `/api/admin/registration/<uid>` | Full registration details |
| POST | `/api/admin/registration/<uid>/check-in` | Check attendee in |
| POST | `/api/admin/registration/<uid>/undo-check-in` | Revert check-in |
| GET | `/api/admin/export` | CSV download |
| GET | `/api/admin/events` | List events |

### Admin-Only *(role = admin)*
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/admin/events` | Create event |
| PUT | `/api/admin/events/<id>` | Update event |
| DELETE | `/api/admin/registration/<uid>` | Delete registration |
| GET | `/api/admin/audit-log` | View audit trail |

---

## ⚙️ Configuration

All settings are configured via environment variables. Copy `.env.example` → `.env` and edit:

| Variable | Default | Purpose |
|----------|---------|---------|
| `ZCC_SECRET_KEY` | *(random per start)* | Flask session signing key — **set this in production** |
| `ZCC_DB_PATH` | `./zcc.db` | SQLite database path |
| `ZCC_HOST` | `0.0.0.0` | Bind address |
| `ZCC_PORT` | `5000` | Listen port |
| `ZCC_DEBUG` | `0` | Enable debug mode |
| `ZCC_HTTPS` | `0` | Enables `Secure` cookie flag |
| `ZCC_ADMIN_USER` | `admin` | Default admin username |
| `ZCC_ADMIN_PASSWORD` | `zcc2025` | Default admin password *(change!)* |
| `ZCC_OPERATOR_USER` | `operator` | Default operator username |
| `ZCC_OPERATOR_PASSWORD` | `operator2025` | Default operator password *(change!)* |
| `ZCC_LOG_REQUESTS` | `1` | Log every request |

---

## 🚢 Running in Production

The pilot works on Flask's dev server, but for real usage run behind Gunicorn + nginx:

```bash
# 1. Set secrets via environment
export ZCC_SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
export ZCC_ADMIN_PASSWORD='your-strong-password'
export ZCC_HTTPS=1

# 2. Initialize database
python -c "from backend import init_db; init_db()"

# 3. Run with gunicorn (4 workers)
gunicorn "run:app" -w 4 -b 0.0.0.0:5000 --access-logfile -
```

Then put nginx in front with HTTPS and pass `X-Forwarded-For` / `X-Forwarded-Proto` headers.

---

## 🗄️ Database Schema

Auto-created on first run (SQLite).

| Table | Purpose |
|-------|---------|
| `events` | Event definitions (name, venue, dates, capacity, status) |
| `registrations` | Attendee records with QR UID, personal & church details, check-in state |
| `admin_users` | Portal accounts (hashed passwords, role, active flag) |
| `check_in_log` | Every check-in & undo action with timestamp and IP |
| `audit_log` | All privileged admin actions for compliance |

All foreign keys enforced, all hot columns indexed.

---

## 🔐 Before Production Deployment

This is a **pilot** — functional and tested, but not production-hardened. Before onboarding real members:

- [ ] **Change all default passwords** via env vars
- [ ] **Set a real `ZCC_SECRET_KEY`** (never let it auto-generate in production — sessions will break on restart)
- [ ] **Switch to PostgreSQL** (SQLite fine for pilot; for scale use Postgres)
- [ ] **Upgrade password hashing** from SHA-256 to `bcrypt` or `argon2`
- [ ] **Serve behind HTTPS** with valid certs (Let's Encrypt)
- [ ] **Set `ZCC_HTTPS=1`** so session cookies get the `Secure` flag
- [ ] **Move rate limiting to Redis** (flask-limiter + Redis) for multi-worker deployments
- [ ] **POPIA compliance review**: consent checkboxes, retention policy, right to deletion, SAPA notification
- [ ] **Encrypt ID numbers at rest** (app-level encryption before DB write)
- [ ] **Add 2FA** for admin accounts
- [ ] **Set up automated DB backups** (e.g. daily snapshots)
- [ ] **Add email/SMS confirmation** for registrations
- [ ] **Configure a reverse proxy** (nginx) with request size limits
- [ ] **Monitoring**: ship logs to a central service, alert on `/api/health` failures

---

## 📝 License

Built as a pilot for ZCC. Adapt freely.
