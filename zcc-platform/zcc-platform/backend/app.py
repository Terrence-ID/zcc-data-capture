"""
ZCC Event Platform — Flask application factory.
"""
import os
import secrets
import logging
from datetime import datetime
from functools import wraps

from flask import Flask, request, jsonify, send_from_directory, session, g, Response

from .config import Config
from .database import get_db, init_db, hash_password, log_audit
from .validators import validate_registration
from .rate_limit import limiter


# ─── App factory ─────────────────────────────────────────────────
def create_app():
    static_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'static'
    )
    app = Flask(__name__, static_folder=static_dir, static_url_path='/static')
    app.config.from_object(Config)

    _setup_logging(app)
    _register_request_hooks(app)
    _register_error_handlers(app)
    _register_routes(app)

    return app


def _setup_logging(app):
    """Configure app logging."""
    logging.basicConfig(
        level=logging.INFO,
        format='[%(asctime)s] %(levelname)s %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    app.logger.setLevel(logging.INFO)


def _register_request_hooks(app):
    """Request lifecycle hooks."""
    @app.before_request
    def _before():
        g.start_time = datetime.now()
        g.client_ip = request.headers.get('X-Forwarded-For', request.remote_addr)

    @app.after_request
    def _after(response):
        if app.config.get('LOG_REQUESTS') and not request.path.startswith('/static'):
            duration = (datetime.now() - g.start_time).total_seconds() * 1000
            app.logger.info(
                f'{request.method} {request.path} → {response.status_code} '
                f'({duration:.0f}ms) from {g.client_ip}'
            )
        return response


def _register_error_handlers(app):
    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith('/api/'):
            return jsonify({'error': 'Not found'}), 404
        return send_from_directory(app.static_folder, 'user.html')

    @app.errorhandler(500)
    def server_error(e):
        app.logger.exception('Server error')
        return jsonify({'error': 'Internal server error'}), 500

    @app.errorhandler(429)
    def too_many(e):
        return jsonify({'error': 'Too many requests — please slow down'}), 429


# ─── Auth decorators ─────────────────────────────────────────────
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'admin_user' not in session:
            return jsonify({'error': 'Authentication required'}), 401
        return f(*args, **kwargs)
    return decorated


def admin_role_required(role):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if 'admin_user' not in session:
                return jsonify({'error': 'Authentication required'}), 401
            if session.get('admin_role') != role and session.get('admin_role') != 'admin':
                return jsonify({'error': 'Insufficient permissions'}), 403
            return f(*args, **kwargs)
        return decorated
    return decorator


def rate_limited(max_per_minute, key_prefix='default'):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            key = f'{key_prefix}:{g.client_ip}'
            allowed, retry_after = limiter.check(key, max_per_minute)
            if not allowed:
                resp = jsonify({
                    'error': f'Rate limit exceeded. Try again in {retry_after}s.'
                })
                resp.status_code = 429
                resp.headers['Retry-After'] = str(retry_after)
                return resp
            return f(*args, **kwargs)
        return decorated
    return decorator


# ─── Helpers ─────────────────────────────────────────────────────
def generate_uid():
    """Generate unique registration ID: ZCC-XXXXXX-XXXXX."""
    return f'ZCC-{secrets.token_hex(3).upper()}-{secrets.token_hex(3).upper()[:5]}'


# ═══════════════════════════════════════════════════════════════
# ROUTES
# ═══════════════════════════════════════════════════════════════
def _register_routes(app):
    # ─── Static pages ────────────────────────────────────────────
    @app.route('/')
    def user_portal():
        return send_from_directory(app.static_folder, 'user.html')

    @app.route('/admin')
    @app.route('/admin/')
    def admin_portal():
        return send_from_directory(app.static_folder, 'admin.html')

    # ─── Health check ────────────────────────────────────────────
    @app.route('/api/health')
    def health():
        try:
            conn = get_db()
            conn.execute('SELECT 1').fetchone()
            conn.close()
            return jsonify({
                'status': 'ok',
                'version': '1.0.0-pilot',
                'timestamp': datetime.utcnow().isoformat() + 'Z',
                'database': 'connected'
            })
        except Exception as e:
            return jsonify({'status': 'error', 'detail': str(e)}), 503

    # ═══ PUBLIC API ══════════════════════════════════════════════
    @app.route('/api/events/active', methods=['GET'])
    def get_active_event():
        conn = get_db()
        event = conn.execute(
            'SELECT * FROM events WHERE status = ? ORDER BY start_date DESC LIMIT 1',
            ('active',)
        ).fetchone()
        conn.close()
        if not event:
            return jsonify({'error': 'No active event'}), 404
        return jsonify(dict(event))

    @app.route('/api/register', methods=['POST'])
    @rate_limited(Config.RATE_LIMIT_REGISTER, 'register')
    def register():
        data = request.get_json() or {}

        # Validate input
        valid, result = validate_registration(data)
        if not valid:
            return jsonify({'error': 'Validation failed', 'fields': result}), 400
        cleaned = result

        # Attendance is free text — enforce length
        attendance = cleaned['attendance']

        conn = get_db()
        try:
            event = conn.execute(
                'SELECT * FROM events WHERE status = ? ORDER BY start_date DESC LIMIT 1',
                ('active',)
            ).fetchone()
            if not event:
                return jsonify({'error': 'No active event accepting registrations'}), 404

            # Duplicate check
            existing = conn.execute(
                'SELECT uid FROM registrations WHERE id_number = ? AND event_id = ?',
                (cleaned['id_number'], event['id'])
            ).fetchone()
            if existing:
                return jsonify({
                    'error': 'This ID number is already registered for this event.',
                    'existing_uid': existing['uid']
                }), 409

            # Capacity check
            count = conn.execute(
                'SELECT COUNT(*) as c FROM registrations WHERE event_id = ?',
                (event['id'],)
            ).fetchone()['c']
            if event['capacity'] > 0 and count >= event['capacity']:
                return jsonify({'error': 'Event has reached full capacity.'}), 400

            # Unique UID (retry on the rare chance of collision)
            for _ in range(5):
                uid = generate_uid()
                if not conn.execute(
                    'SELECT 1 FROM registrations WHERE uid = ?', (uid,)
                ).fetchone():
                    break

            conn.execute('''
                INSERT INTO registrations
                (uid, event_id, first_name, last_name, id_number, phone, email,
                 region, congregation, role, attendance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                uid, event['id'],
                cleaned['first_name'], cleaned['last_name'],
                cleaned['id_number'], cleaned['phone'],
                cleaned.get('email', ''),
                cleaned['region'], cleaned['congregation'],
                cleaned['role'], attendance
            ))
            conn.commit()

            registration = conn.execute(
                'SELECT * FROM registrations WHERE uid = ?', (uid,)
            ).fetchone()

            app.logger.info(f'New registration: {uid} ({cleaned["first_name"]} {cleaned["last_name"]})')

            return jsonify({
                'success': True,
                'registration': dict(registration),
                'event': dict(event)
            })
        finally:
            conn.close()

    @app.route('/api/registration/<uid>', methods=['GET'])
    def lookup_registration(uid):
        """Public lookup — returns masked ID only."""
        conn = get_db()
        reg = conn.execute(
            'SELECT r.*, e.name as event_name, e.venue, e.start_date, e.end_date '
            'FROM registrations r JOIN events e ON r.event_id = e.id '
            'WHERE r.uid = ?', (uid,)
        ).fetchone()
        conn.close()
        if not reg:
            return jsonify({'error': 'Registration not found'}), 404
        data = dict(reg)
        if data.get('id_number'):
            data['id_number'] = data['id_number'][:3] + '****' + data['id_number'][-3:]
        return jsonify(data)

    # ═══ ADMIN AUTH ══════════════════════════════════════════════
    @app.route('/api/admin/login', methods=['POST'])
    @rate_limited(Config.RATE_LIMIT_LOGIN, 'login')
    def admin_login():
        data = request.get_json() or {}
        username = (data.get('username') or '').strip()
        password = data.get('password') or ''

        if not username or not password:
            return jsonify({'error': 'Username and password required'}), 400

        conn = get_db()
        user = conn.execute(
            'SELECT * FROM admin_users WHERE username = ? AND active = 1', (username,)
        ).fetchone()

        if not user or user['password_hash'] != hash_password(password):
            conn.close()
            app.logger.warning(f'Failed login for "{username}" from {g.client_ip}')
            return jsonify({'error': 'Invalid credentials'}), 401

        conn.execute(
            'UPDATE admin_users SET last_login = CURRENT_TIMESTAMP WHERE id = ?',
            (user['id'],)
        )
        conn.commit()
        conn.close()

        session.permanent = True
        session['admin_user'] = user['username']
        session['admin_name'] = user['full_name']
        session['admin_role'] = user['role']

        log_audit(user['username'], 'login', ip=g.client_ip)
        app.logger.info(f'Login: {user["username"]} ({user["role"]}) from {g.client_ip}')

        return jsonify({
            'success': True,
            'user': {
                'username': user['username'],
                'full_name': user['full_name'],
                'role': user['role']
            }
        })

    @app.route('/api/admin/logout', methods=['POST'])
    def admin_logout():
        user = session.get('admin_user')
        if user:
            log_audit(user, 'logout', ip=g.client_ip)
        session.clear()
        return jsonify({'success': True})

    @app.route('/api/admin/me', methods=['GET'])
    def admin_me():
        if 'admin_user' not in session:
            return jsonify({'authenticated': False}), 200
        return jsonify({
            'authenticated': True,
            'user': {
                'username': session['admin_user'],
                'full_name': session.get('admin_name'),
                'role': session.get('admin_role')
            }
        })

    # ═══ ADMIN DASHBOARD STATS ═══════════════════════════════════
    @app.route('/api/admin/stats', methods=['GET'])
    @admin_required
    def admin_stats():
        conn = get_db()
        c = conn.cursor()

        total = c.execute('SELECT COUNT(*) as c FROM registrations').fetchone()['c']
        checked_in = c.execute(
            'SELECT COUNT(*) as c FROM registrations WHERE checked_in = 1'
        ).fetchone()['c']
        today = datetime.now().strftime('%Y-%m-%d')
        today_reg = c.execute(
            "SELECT COUNT(*) as c FROM registrations WHERE DATE(created_at) = ?",
            (today,)
        ).fetchone()['c']

        by_region = c.execute(
            'SELECT region, COUNT(*) as count FROM registrations '
            'GROUP BY region ORDER BY count DESC'
        ).fetchall()

        by_role = c.execute(
            'SELECT role, COUNT(*) as count FROM registrations '
            'GROUP BY role ORDER BY count DESC'
        ).fetchall()

        by_attendance = c.execute(
            'SELECT attendance, COUNT(*) as count FROM registrations '
            'GROUP BY attendance ORDER BY count DESC'
        ).fetchall()

        over_time = c.execute('''
            SELECT DATE(created_at) as date, COUNT(*) as count
            FROM registrations
            WHERE created_at >= DATE('now', '-7 days')
            GROUP BY DATE(created_at)
            ORDER BY date ASC
        ''').fetchall()

        conn.close()

        return jsonify({
            'total_registrations': total,
            'checked_in': checked_in,
            'not_checked_in': total - checked_in,
            'registered_today': today_reg,
            'by_region': [dict(r) for r in by_region],
            'by_role': [dict(r) for r in by_role],
            'by_attendance': [dict(r) for r in by_attendance],
            'over_time': [dict(r) for r in over_time]
        })

    # ═══ ADMIN REGISTRATIONS ═════════════════════════════════════
    @app.route('/api/admin/registrations', methods=['GET'])
    @admin_required
    def list_registrations():
        search = request.args.get('search', '').strip()
        region = request.args.get('region', '').strip()
        role = request.args.get('role', '').strip()
        status = request.args.get('status', '').strip()
        limit = min(int(request.args.get('limit', 500)), 5000)

        query = 'SELECT * FROM registrations WHERE 1=1'
        params = []

        if search:
            query += '''
                AND (first_name LIKE ? OR last_name LIKE ? OR uid LIKE ?
                OR id_number LIKE ? OR phone LIKE ? OR congregation LIKE ?)
            '''
            like = f'%{search}%'
            params.extend([like] * 6)

        if region:
            query += ' AND region = ?'
            params.append(region)
        if role:
            query += ' AND role = ?'
            params.append(role)
        if status == 'checked_in':
            query += ' AND checked_in = 1'
        elif status == 'not_checked_in':
            query += ' AND checked_in = 0'

        query += f' ORDER BY created_at DESC LIMIT {limit}'

        conn = get_db()
        rows = conn.execute(query, params).fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])

    @app.route('/api/admin/registration/<uid>', methods=['GET'])
    @admin_required
    def get_registration(uid):
        conn = get_db()
        reg = conn.execute(
            'SELECT r.*, e.name as event_name, e.venue '
            'FROM registrations r JOIN events e ON r.event_id = e.id '
            'WHERE r.uid = ?', (uid,)
        ).fetchone()
        conn.close()
        if not reg:
            return jsonify({'error': 'Registration not found'}), 404
        return jsonify(dict(reg))

    @app.route('/api/admin/registration/<uid>/check-in', methods=['POST'])
    @admin_required
    def check_in(uid):
        conn = get_db()
        reg = conn.execute(
            'SELECT * FROM registrations WHERE uid = ?', (uid,)
        ).fetchone()
        if not reg:
            conn.close()
            return jsonify({'error': 'Registration not found'}), 404

        if reg['checked_in']:
            conn.close()
            return jsonify({
                'error': 'Already checked in',
                'check_in_time': reg['check_in_time'],
                'registration': dict(reg)
            }), 409

        now = datetime.utcnow().isoformat() + 'Z'
        conn.execute(
            'UPDATE registrations SET checked_in = 1, check_in_time = ? WHERE uid = ?',
            (now, uid)
        )
        conn.execute('''
            INSERT INTO check_in_log (registration_uid, admin_username, action, ip_address)
            VALUES (?, ?, ?, ?)
        ''', (uid, session.get('admin_user'), 'check_in', g.client_ip))
        conn.commit()
        updated = conn.execute(
            'SELECT * FROM registrations WHERE uid = ?', (uid,)
        ).fetchone()
        conn.close()

        log_audit(session.get('admin_user'), 'check_in', 'registration', uid, ip=g.client_ip)
        return jsonify({'success': True, 'registration': dict(updated)})

    @app.route('/api/admin/registration/<uid>/undo-check-in', methods=['POST'])
    @admin_required
    def undo_check_in(uid):
        conn = get_db()
        conn.execute(
            'UPDATE registrations SET checked_in = 0, check_in_time = NULL WHERE uid = ?',
            (uid,)
        )
        conn.execute('''
            INSERT INTO check_in_log (registration_uid, admin_username, action, ip_address)
            VALUES (?, ?, ?, ?)
        ''', (uid, session.get('admin_user'), 'undo_check_in', g.client_ip))
        conn.commit()
        conn.close()
        log_audit(session.get('admin_user'), 'undo_check_in', 'registration', uid, ip=g.client_ip)
        return jsonify({'success': True})

    @app.route('/api/admin/registration/<uid>', methods=['DELETE'])
    @admin_role_required('admin')
    def delete_registration(uid):
        conn = get_db()
        conn.execute('DELETE FROM registrations WHERE uid = ?', (uid,))
        conn.commit()
        conn.close()
        log_audit(session.get('admin_user'), 'delete', 'registration', uid, ip=g.client_ip)
        return jsonify({'success': True})

    @app.route('/api/admin/export', methods=['GET'])
    @admin_required
    def export_csv():
        conn = get_db()
        rows = conn.execute(
            'SELECT * FROM registrations ORDER BY created_at DESC'
        ).fetchall()
        conn.close()

        headers = ['UID', 'First Name', 'Last Name', 'ID Number', 'Phone', 'Email',
                   'Region', 'Congregation', 'Role', 'Attendance',
                   'Checked In', 'Check-in Time', 'Registered At']
        lines = [','.join(headers)]
        for r in rows:
            line = [
                r['uid'], r['first_name'], r['last_name'], r['id_number'],
                r['phone'], r['email'] or '',
                r['region'], r['congregation'], r['role'], r['attendance'],
                'Yes' if r['checked_in'] else 'No',
                r['check_in_time'] or '', r['created_at']
            ]
            line = ['"' + str(v).replace('"', '""') + '"' for v in line]
            lines.append(','.join(line))

        log_audit(session.get('admin_user'), 'export_csv', ip=g.client_ip)

        return Response(
            '\n'.join(lines),
            mimetype='text/csv',
            headers={
                'Content-Disposition': (
                    f'attachment; filename=zcc_registrations_'
                    f'{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
                )
            }
        )

    # ═══ ADMIN EVENTS ════════════════════════════════════════════
    @app.route('/api/admin/events', methods=['GET'])
    @admin_required
    def list_events():
        conn = get_db()
        rows = conn.execute(
            'SELECT * FROM events ORDER BY start_date DESC'
        ).fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])

    @app.route('/api/admin/events', methods=['POST'])
    @admin_role_required('admin')
    def create_event():
        data = request.get_json() or {}
        if not data.get('name') or not data.get('start_date') or not data.get('end_date'):
            return jsonify({'error': 'Name, start_date and end_date are required'}), 400

        conn = get_db()
        c = conn.cursor()
        c.execute('''
            INSERT INTO events (name, description, venue, start_date, end_date, capacity, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            data['name'], data.get('description', ''), data.get('venue', ''),
            data['start_date'], data['end_date'],
            int(data.get('capacity', 0)), data.get('status', 'active')
        ))
        conn.commit()
        event_id = c.lastrowid
        event = c.execute('SELECT * FROM events WHERE id = ?', (event_id,)).fetchone()
        conn.close()

        log_audit(session.get('admin_user'), 'create_event', 'event',
                  str(event_id), data.get('name'), ip=g.client_ip)
        return jsonify(dict(event))

    @app.route('/api/admin/events/<int:event_id>', methods=['PUT'])
    @admin_role_required('admin')
    def update_event(event_id):
        data = request.get_json() or {}
        conn = get_db()
        conn.execute('''
            UPDATE events SET name = ?, description = ?, venue = ?,
            start_date = ?, end_date = ?, capacity = ?, status = ?
            WHERE id = ?
        ''', (
            data['name'], data.get('description', ''), data.get('venue', ''),
            data['start_date'], data['end_date'],
            int(data.get('capacity', 0)), data.get('status', 'active'),
            event_id
        ))
        conn.commit()
        conn.close()
        log_audit(session.get('admin_user'), 'update_event', 'event',
                  str(event_id), ip=g.client_ip)
        return jsonify({'success': True})

    @app.route('/api/admin/audit-log', methods=['GET'])
    @admin_role_required('admin')
    def audit_log():
        limit = min(int(request.args.get('limit', 100)), 1000)
        conn = get_db()
        rows = conn.execute(
            'SELECT * FROM audit_log ORDER BY timestamp DESC LIMIT ?', (limit,)
        ).fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])
