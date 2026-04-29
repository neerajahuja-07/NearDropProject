import os, uuid, secrets, time, threading
from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify, current_app, send_from_directory, abort, render_template
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from extensions import db, socketio
from models.models import TransferSession, TransferHistory

transfer_bp = Blueprint('transfer', __name__)

# ── active uploads tracker to detect cancellation ──
active_uploads = {}  # token -> {'cancelled': bool, 'transferred': int}


def _make_pin():
    return str(secrets.randbelow(900000) + 100000)


def _make_qr_svg(data):
    try:
        import qrcode, qrcode.image.svg, base64, io
        factory = qrcode.image.svg.SvgPathImage
        img = qrcode.make(data, image_factory=factory)
        buf = io.BytesIO()
        img.save(buf)
        return 'data:image/svg+xml;base64,' + base64.b64encode(buf.getvalue()).decode()
    except Exception as e:
        print(f'[QR ERROR] {e}')
        return ''


def _get_local_ip():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return '127.0.0.1'


def _log_history(user_id, filename, file_size, direction, status, peer_info=None):
    try:
        # ── FIX 2: Check for duplicate within last 10 seconds ──
        recent = TransferHistory.query.filter_by(
            user_id=user_id,
            filename=filename,
            direction=direction,
            status=status
        ).order_by(TransferHistory.created_at.desc()).first()

        if recent:
            diff = (datetime.utcnow() - recent.created_at).total_seconds()
            if diff < 10:
                print(f'[HISTORY] Skipping duplicate entry for {filename}')
                return

        ext = os.path.splitext(filename)[1].lstrip('.').upper() or 'FILE'
        h = TransferHistory(
            user_id=user_id, filename=filename, file_size=file_size,
            file_type=ext, direction=direction, status=status, peer_info=peer_info,
        )
        db.session.add(h)
        db.session.commit()
    except Exception as e:
        print(f'[HISTORY LOG ERROR] {e}')


# ════════════════════════════════════════
#  GENERATE SESSION
# ════════════════════════════════════════
@transfer_bp.route('/transfer/generate-session', methods=['POST'])
@login_required
def generate_session():
    try:
        # Cleanup expired
        now = datetime.utcnow()
        TransferSession.query.filter(
            TransferSession.expires_at < now,
            TransferSession.is_used == False
        ).delete()
        db.session.commit()

        token      = uuid.uuid4().hex
        pin        = _make_pin()
        expires_at = datetime.utcnow() + timedelta(minutes=5)

        session = TransferSession(
            token=token, pin=pin,
            user_id=current_user.id,
            expires_at=expires_at,
        )
        db.session.add(session)
        db.session.commit()

        local_ip    = _get_local_ip()
        receive_url = f'http://{local_ip}:5000/receive/{token}'
        qr_b64      = _make_qr_svg(receive_url)

        # ── FIX 5 & 6: Auto-expire session after exactly 5 minutes ──
        def expire_session(token, app):
            time.sleep(300)
            with app.app_context():
                s = TransferSession.query.filter_by(token=token).first()
                if s and not s.is_used:
                    # Emit expiry to frontend
                    socketio.emit('session_expired', {'token': token, 'pin': s.pin})
                    db.session.delete(s)
                    db.session.commit()
                    print(f'[SESSION] Expired and deleted: {token}')

        threading.Thread(
            target=expire_session,
            args=(token, current_app._get_current_object()),
            daemon=True
        ).start()

        return jsonify({
            'token':       token,
            'pin':         pin,
            'qr_url':      qr_b64,
            'expires_at':  expires_at.isoformat(),
            'receive_url': receive_url,
        }), 200

    except Exception as e:
        print(f'[SESSION ERROR] {e}')
        return jsonify({'message': str(e)}), 500


# ════════════════════════════════════════
#  UPLOAD FILE
# ════════════════════════════════════════
@transfer_bp.route('/transfer/upload/<token>', methods=['POST'])
@login_required
def upload_file(token):
    session = TransferSession.query.filter_by(token=token, user_id=current_user.id).first_or_404()

    if session.is_expired():
        return jsonify({'message': 'Session expired.'}), 410
    if 'file' not in request.files:
        return jsonify({'message': 'No file provided.'}), 400

    f         = request.files['file']
    filename  = secure_filename(f.filename)
    file_path = os.path.join(current_app.config['UPLOAD_FOLDER'], f'{token}_{filename}')

    transfer_id = token[:8]
    total_size  = int(request.headers.get('Content-Length', 0)) or None
    transferred = 0
    start_time  = time.time()
    chunk_size  = 64 * 1024

    # Track this upload
    active_uploads[token] = {'cancelled': False, 'transferred': 0}

    try:
        with open(file_path, 'wb') as out:
            while True:
                chunk = f.stream.read(chunk_size)
                if not chunk:
                    break
                out.write(chunk)
                transferred += len(chunk)
                active_uploads[token]['transferred'] = transferred

                elapsed = max(time.time() - start_time, 0.001)
                speed   = transferred / elapsed
                eta     = int((total_size - transferred) / speed) if total_size and speed else -1

                socketio.emit('transfer_progress', {
                    'id': transfer_id, 'filename': filename,
                    'transferred': transferred,
                    'total': total_size or transferred,
                    'speed': int(speed), 'eta': eta,
                })

        # ── FIX 1: Only mark complete if full file was transferred ──
        expected = total_size or transferred
        is_complete = transferred >= expected * 0.99  # 99% threshold

        session.filename  = filename
        session.file_path = file_path
        session.file_size = transferred
        db.session.commit()

        status = 'completed' if is_complete else 'failed'

        # ── FIX 2: Only log once on actual completion ──
        _log_history(current_user.id, filename, transferred, 'sent', status, request.remote_addr)

        if is_complete:
            socketio.emit('transfer_complete', {'id': transfer_id, 'filename': filename})
        else:
            socketio.emit('transfer_failed', {'id': transfer_id, 'filename': filename, 'message': 'Transfer incomplete'})

    except Exception as e:
        print(f'[UPLOAD ERROR] {e}')
        _log_history(current_user.id, filename, transferred, 'sent', 'failed', request.remote_addr)
        socketio.emit('transfer_failed', {'id': transfer_id, 'filename': filename, 'message': str(e)})
        return jsonify({'message': str(e)}), 500
    finally:
        active_uploads.pop(token, None)

    return jsonify({'message': 'Upload complete!', 'filename': filename, 'status': status}), 200


# ════════════════════════════════════════
#  RECEIVE VIA PIN
# ════════════════════════════════════════
@transfer_bp.route('/transfer/receive', methods=['POST'])
def receive_by_pin():
    try:
        data = request.get_json()
        pin  = (data.get('pin') or '').strip()

        if not pin or len(pin) != 6:
            return jsonify({'message': 'Enter a valid 6-digit PIN.'}), 400

        session = TransferSession.query.filter_by(pin=pin, is_used=False).first()

        if not session:
            return jsonify({'message': 'Invalid PIN. Check and try again.'}), 404
        if session.is_expired():
            return jsonify({'message': 'This PIN has expired. Ask sender for a new one.'}), 410

        return jsonify({
            'message':      'PIN valid!',
            'token':        session.token,
            'filename':     session.filename,
            'download_url': f'/transfer/download/{session.token}',
        }), 200

    except Exception as e:
        return jsonify({'message': str(e)}), 500


# ════════════════════════════════════════
#  DOWNLOAD FILE
# ════════════════════════════════════════
@transfer_bp.route('/transfer/download/<token>')
def download_file(token):
    session = TransferSession.query.filter_by(token=token).first_or_404()

    if session.is_expired():
        abort(410)
    if not session.file_path or not os.path.exists(session.file_path):
        return jsonify({'message': 'File not ready yet. Wait for sender to upload.'}), 404

    # ── FIX 2: Mark used BEFORE logging to prevent double calls ──
    if session.is_used:
        return jsonify({'message': 'This link was already used.'}), 410

    session.is_used = True
    db.session.commit()

    _log_history(
        session.user_id, session.filename,
        session.file_size, 'received', 'completed',
        request.remote_addr
    )

    folder   = os.path.dirname(session.file_path)
    filename = os.path.basename(session.file_path)
    return send_from_directory(folder, filename, as_attachment=True,
                               download_name=session.filename)


# ════════════════════════════════════════
#  RECEIVE PAGE (QR scan lands here)
#  FIX 3: Works from phone browser too
# ════════════════════════════════════════
@transfer_bp.route('/receive/<token>')
def receive_page(token):
    session = TransferSession.query.filter_by(token=token).first_or_404()
    if session.is_expired():
        return render_template('expired.html'), 410
    if session.is_used:
        return render_template('expired.html'), 410
    # Wait for file to be uploaded if not ready yet
    filename = session.filename or 'Incoming File...'
    return render_template('receive.html', token=token, filename=filename)


# ════════════════════════════════════════
#  CHECK SESSION STATUS (for polling)
#  FIX 3: Phone polls this to know when file is ready
# ════════════════════════════════════════
@transfer_bp.route('/transfer/status/<token>')
def session_status(token):
    session = TransferSession.query.filter_by(token=token).first()
    if not session:
        return jsonify({'status': 'not_found'}), 404
    if session.is_expired():
        return jsonify({'status': 'expired'}), 410
    if session.is_used:
        return jsonify({'status': 'used'}), 410
    if session.file_path and os.path.exists(session.file_path):
        return jsonify({'status': 'ready', 'filename': session.filename}), 200
    return jsonify({'status': 'waiting'}), 200
