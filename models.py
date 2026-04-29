from datetime import datetime
from flask_login import UserMixin
from extensions import db


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id         = db.Column(db.Integer,     primary_key=True)
    name       = db.Column(db.String(120), nullable=False)
    email      = db.Column(db.String(200), unique=True, nullable=False)
    password   = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime,    default=datetime.utcnow)

    sessions = db.relationship('TransferSession', backref='owner', lazy=True, cascade='all, delete-orphan')
    history  = db.relationship('TransferHistory', backref='owner', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {'id': self.id, 'name': self.name, 'email': self.email}


class TransferSession(db.Model):
    __tablename__ = 'transfer_sessions'

    id         = db.Column(db.Integer,     primary_key=True)
    token      = db.Column(db.String(64),  unique=True, nullable=False)
    pin        = db.Column(db.String(6),   nullable=False)
    user_id    = db.Column(db.Integer,     db.ForeignKey('users.id'), nullable=False)
    filename   = db.Column(db.String(512), nullable=True)
    file_path  = db.Column(db.String(512), nullable=True)
    file_size  = db.Column(db.BigInteger,  nullable=True)
    created_at = db.Column(db.DateTime,    default=datetime.utcnow)
    expires_at = db.Column(db.DateTime,    nullable=False)
    is_used    = db.Column(db.Boolean,     default=False)

    def is_expired(self):
        return datetime.utcnow() > self.expires_at

    def to_dict(self):
        return {
            'id':         self.id,
            'token':      self.token,
            'pin':        self.pin,
            'filename':   self.filename,
            'file_size':  self.file_size,
            'expires_at': self.expires_at.isoformat(),
            'is_used':    self.is_used,
        }


class TransferHistory(db.Model):
    __tablename__ = 'transfer_history'

    id         = db.Column(db.Integer,     primary_key=True)
    user_id    = db.Column(db.Integer,     db.ForeignKey('users.id'), nullable=False)
    filename   = db.Column(db.String(512), nullable=False)
    file_size  = db.Column(db.BigInteger,  default=0)
    file_type  = db.Column(db.String(64),  nullable=True)
    direction  = db.Column(db.String(10),  nullable=False)
    status     = db.Column(db.String(20),  default='completed')
    peer_info  = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime,    default=datetime.utcnow)

    def to_dict(self):
        return {
            'id':         self.id,
            'filename':   self.filename,
            'size':       self.file_size,
            'file_type':  self.file_type,
            'direction':  self.direction,
            'status':     self.status,
            'peer_info':  self.peer_info,
            'created_at': self.created_at.isoformat(),
        }
