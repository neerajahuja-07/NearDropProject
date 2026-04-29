from flask import Flask
from extensions import db, login_mgr, socketio
import os

def create_app():
    app = Flask(__name__)

    app.config['SECRET_KEY']                     = 'localdrop-secret-change-me'
    app.config['SQLALCHEMY_DATABASE_URI']        = 'sqlite:///localdrop.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['UPLOAD_FOLDER']                  = os.path.join(os.path.dirname(__file__), 'uploads')
    app.config['MAX_CONTENT_LENGTH']             = None

    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Init all extensions with app
    db.init_app(app)
    login_mgr.init_app(app)
    login_mgr.login_view = 'auth.index'
    socketio.init_app(app, cors_allowed_origins='*', async_mode='eventlet')

    # Import models after db is ready
    from models.models import User

    @login_mgr.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    # Register blueprints
    from routes.auth     import auth_bp
    from routes.transfer import transfer_bp
    from routes.history  import history_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(transfer_bp)
    app.register_blueprint(history_bp)

    # Create all DB tables
    with app.app_context():
        db.create_all()

    return app


if __name__ == '__main__':
    app = create_app()
    print("\n✅  LocalDrop is running!")
    print("   Open in browser → http://localhost:5000\n")
    socketio.run(app, host='0.0.0.0', port=5000, debug=True)
