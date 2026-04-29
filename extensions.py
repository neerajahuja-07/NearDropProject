# extensions.py — All Flask extensions live here to avoid circular imports
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_socketio import SocketIO

db        = SQLAlchemy()
login_mgr = LoginManager()
socketio  = SocketIO()
