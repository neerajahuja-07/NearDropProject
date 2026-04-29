from flask import Blueprint, request, jsonify, render_template, redirect, url_for
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db
from models.models import User

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('auth.dashboard'))
    return render_template('login.html')


@auth_bp.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')


@auth_bp.route('/auth/signup', methods=['POST'])
def signup():
    try:
        data = request.get_json()
        if not data:
            return jsonify({'message': 'No data received.'}), 400

        name     = (data.get('name')     or '').strip()
        email    = (data.get('email')    or '').strip().lower()
        password =  data.get('password') or ''

        if not name or not email or not password:
            return jsonify({'message': 'All fields are required.'}), 400
        if len(password) < 6:
            return jsonify({'message': 'Password must be at least 6 characters.'}), 400
        if User.query.filter_by(email=email).first():
            return jsonify({'message': 'An account with this email already exists.'}), 409

        hashed = generate_password_hash(password, method='pbkdf2:sha256')
        user   = User(name=name, email=email, password=hashed)
        db.session.add(user)
        db.session.commit()

        return jsonify({'message': 'Account created successfully!'}), 201

    except Exception as e:
        db.session.rollback()
        print(f'[SIGNUP ERROR] {e}')
        return jsonify({'message': f'Server error: {str(e)}'}), 500


@auth_bp.route('/auth/login', methods=['POST'])
def login():
    try:
        data = request.get_json()
        if not data:
            return jsonify({'message': 'No data received.'}), 400

        email    = (data.get('email')    or '').strip().lower()
        password =  data.get('password') or ''
        remember =   data.get('remember', False)

        if not email or not password:
            return jsonify({'message': 'Email and password are required.'}), 400

        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password, password):
            return jsonify({'message': 'Invalid email or password.'}), 401

        login_user(user, remember=remember)
        return jsonify({'message': 'Login successful!', 'name': user.name}), 200

    except Exception as e:
        print(f'[LOGIN ERROR] {e}')
        return jsonify({'message': f'Server error: {str(e)}'}), 500


@auth_bp.route('/auth/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    return jsonify({'message': 'Logged out.'}), 200


@auth_bp.route('/auth/me')
@login_required
def me():
    return jsonify(current_user.to_dict()), 200
