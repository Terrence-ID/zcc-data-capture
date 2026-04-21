"""
Configuration — loads from environment with sensible pilot defaults.

In production, set these via environment variables:
  ZCC_SECRET_KEY, ZCC_DB_PATH, ZCC_DEBUG, ZCC_PORT, ZCC_ADMIN_PASSWORD
"""
import os
import secrets


class Config:
    # Flask
    SECRET_KEY = os.environ.get('ZCC_SECRET_KEY') or secrets.token_hex(32)
    DEBUG = os.environ.get('ZCC_DEBUG', '0') == '1'

    # Database
    DB_PATH = os.environ.get('ZCC_DB_PATH') or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'zcc.db'
    )

    # Server
    HOST = os.environ.get('ZCC_HOST', '0.0.0.0')
    PORT = int(os.environ.get('ZCC_PORT', '5000'))

    # Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    # Set to True in production with HTTPS
    SESSION_COOKIE_SECURE = os.environ.get('ZCC_HTTPS', '0') == '1'
    PERMANENT_SESSION_LIFETIME = 8 * 60 * 60  # 8 hours

    # Rate limits (per IP, per minute)
    RATE_LIMIT_REGISTER = 5       # Public registration endpoint
    RATE_LIMIT_LOGIN = 10         # Admin login attempts

    # Default admin credentials (pilot only — override via env in production)
    DEFAULT_ADMIN_USER = os.environ.get('ZCC_ADMIN_USER', 'admin')
    DEFAULT_ADMIN_PASSWORD = os.environ.get('ZCC_ADMIN_PASSWORD', 'zcc2025')
    DEFAULT_OPERATOR_USER = os.environ.get('ZCC_OPERATOR_USER', 'operator')
    DEFAULT_OPERATOR_PASSWORD = os.environ.get('ZCC_OPERATOR_PASSWORD', 'operator2025')

    # Logging
    LOG_REQUESTS = os.environ.get('ZCC_LOG_REQUESTS', '1') == '1'
