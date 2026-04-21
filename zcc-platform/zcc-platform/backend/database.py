"""
Database layer — schema, connection management, and seed data.
"""
import sqlite3
import hashlib
from contextlib import contextmanager
from .config import Config


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    venue TEXT,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    capacity INTEGER DEFAULT 0,
    status TEXT DEFAULT 'active' CHECK(status IN ('active', 'draft', 'closed')),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS registrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT UNIQUE NOT NULL,
    event_id INTEGER NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    id_number TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT,
    region TEXT NOT NULL,
    congregation TEXT NOT NULL,
    role TEXT NOT NULL,
    attendance TEXT NOT NULL,
    status TEXT DEFAULT 'confirmed',
    checked_in INTEGER DEFAULT 0,
    check_in_time TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_reg_uid ON registrations(uid);
CREATE INDEX IF NOT EXISTS idx_reg_id_number ON registrations(id_number);
CREATE INDEX IF NOT EXISTS idx_reg_event ON registrations(event_id);
CREATE INDEX IF NOT EXISTS idx_reg_region ON registrations(region);
CREATE INDEX IF NOT EXISTS idx_reg_checked_in ON registrations(checked_in);

CREATE TABLE IF NOT EXISTS admin_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT DEFAULT 'operator' CHECK(role IN ('admin', 'operator')),
    active INTEGER DEFAULT 1,
    last_login TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS check_in_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    registration_uid TEXT NOT NULL,
    admin_username TEXT,
    timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
    action TEXT DEFAULT 'check_in',
    ip_address TEXT
);

CREATE INDEX IF NOT EXISTS idx_checkin_uid ON check_in_log(registration_uid);
CREATE INDEX IF NOT EXISTS idx_checkin_time ON check_in_log(timestamp);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_username TEXT,
    action TEXT NOT NULL,
    resource_type TEXT,
    resource_id TEXT,
    details TEXT,
    ip_address TEXT,
    timestamp TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


def get_db():
    """Get a fresh database connection with row factory configured."""
    conn = sqlite3.connect(Config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


@contextmanager
def db_session():
    """Context manager for database sessions with auto-commit/rollback."""
    conn = get_db()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def hash_password(pw):
    """Hash a password. NOTE: Use bcrypt/argon2 in production."""
    return hashlib.sha256(pw.encode()).hexdigest()


def init_db():
    """Create tables and seed default data."""
    with db_session() as conn:
        conn.executescript(SCHEMA)

        # Seed default event if none exists
        cnt = conn.execute('SELECT COUNT(*) as c FROM events').fetchone()['c']
        if cnt == 0:
            conn.execute('''
                INSERT INTO events (name, description, venue, start_date, end_date, capacity, status)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                'Annual Easter Gathering 2025',
                'The annual pilgrimage to Moria — uniting members from around the world in worship and fellowship.',
                'Moria Mountain, Limpopo',
                '2025-04-18',
                '2025-04-21',
                5000,
                'active'
            ))

        # Seed default admin users
        cnt = conn.execute('SELECT COUNT(*) as c FROM admin_users').fetchone()['c']
        if cnt == 0:
            conn.execute('''
                INSERT INTO admin_users (username, password_hash, full_name, role)
                VALUES (?, ?, ?, ?)
            ''', (
                Config.DEFAULT_ADMIN_USER,
                hash_password(Config.DEFAULT_ADMIN_PASSWORD),
                'System Administrator',
                'admin'
            ))
            conn.execute('''
                INSERT INTO admin_users (username, password_hash, full_name, role)
                VALUES (?, ?, ?, ?)
            ''', (
                Config.DEFAULT_OPERATOR_USER,
                hash_password(Config.DEFAULT_OPERATOR_PASSWORD),
                'Gate Operator',
                'operator'
            ))

    print(f'[ZCC] Database ready at {Config.DB_PATH}')


def log_audit(admin_username, action, resource_type=None, resource_id=None,
              details=None, ip=None):
    """Write an audit log entry."""
    try:
        with db_session() as conn:
            conn.execute('''
                INSERT INTO audit_log
                (admin_username, action, resource_type, resource_id, details, ip_address)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (admin_username, action, resource_type, resource_id, details, ip))
    except Exception as e:
        print(f'[AUDIT] Failed to log: {e}')
