from flask import Blueprint, jsonify, request
from flask_login import login_required, current_user
from extensions import db
from models.models import TransferHistory

history_bp = Blueprint('history', __name__)


@history_bp.route('/history/list')
@login_required
def list_history():
    direction = request.args.get('direction')
    search    = request.args.get('q', '').strip()
    query     = TransferHistory.query.filter_by(user_id=current_user.id)
    if direction:
        query = query.filter_by(direction=direction)
    if search:
        query = query.filter(TransferHistory.filename.ilike(f'%{search}%'))
    records = query.order_by(TransferHistory.created_at.desc()).all()
    return jsonify([r.to_dict() for r in records]), 200


@history_bp.route('/history/<int:record_id>', methods=['DELETE'])
@login_required
def delete_record(record_id):
    record = TransferHistory.query.filter_by(id=record_id, user_id=current_user.id).first_or_404()
    db.session.delete(record)
    db.session.commit()
    return jsonify({'message': 'Deleted.'}), 200


# ── FIX 4: Clear all history ──
@history_bp.route('/history/clear', methods=['DELETE'])
@login_required
def clear_history():
    TransferHistory.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    return jsonify({'message': 'History cleared.'}), 200


@history_bp.route('/history/stats')
@login_required
def stats():
    records  = TransferHistory.query.filter_by(user_id=current_user.id).all()
    total    = len(records)
    sent     = sum(1 for r in records if r.direction == 'sent')
    received = sum(1 for r in records if r.direction == 'received')
    total_mb = round(sum(r.file_size or 0 for r in records) / 1_048_576, 2)
    return jsonify({'total': total, 'sent': sent, 'received': received, 'total_mb': total_mb}), 200
