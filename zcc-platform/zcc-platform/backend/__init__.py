"""ZCC Event Platform backend."""
from .app import create_app
from .database import init_db

__version__ = '1.0.0-pilot'
__all__ = ['create_app', 'init_db']
