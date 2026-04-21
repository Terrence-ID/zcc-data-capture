#!/usr/bin/env python3
"""
ZCC Event Platform — main entry point.

Usage:
    python run.py                  # dev server
    ZCC_PORT=8080 python run.py    # custom port
    ZCC_DEBUG=1 python run.py      # debug mode (auto-reload)

Production:
    gunicorn "run:app" -w 4 -b 0.0.0.0:5000
"""
from backend import create_app, init_db
from backend.config import Config

# Initialize DB before creating the app
init_db()

# Flask app — importable as `app` for gunicorn/uwsgi
app = create_app()


def seed_test_data():
    """Seed 20 test registrations. Call with: python run.py --seed"""
    from backend.database import db_session
    from backend.app import generate_uid
    import random

    first_names = ['Sipho', 'Thandi', 'Johannes', 'Nomsa', 'Tebogo', 'Lerato',
                   'Mandla', 'Precious', 'Bongani', 'Zanele', 'Kagiso', 'Palesa']
    last_names = ['Nkosi', 'Mokoena', 'Mabena', 'Dlamini', 'Khumalo', 'Mthembu',
                  'Sithole', 'Ndlovu', 'Mofokeng', 'Ramokgopa']
    regions = ['Gauteng', 'Limpopo', 'Mpumalanga', 'North West', 'KwaZulu-Natal',
               'Western Cape', 'Free State', 'Eastern Cape']
    roles = ['General Member', 'Choir Member', 'Youth Member', "Women's League",
             "Men's League", 'Deacon / Deaconess']
    congregations = ['Soshanguve Circuit 4', 'Polokwane Circuit 1', 'Mamelodi East',
                     'Tembisa West', 'Atteridgeville', 'Katlehong Circuit 2']

    count_before = 0
    with db_session() as conn:
        count_before = conn.execute('SELECT COUNT(*) as c FROM registrations').fetchone()['c']
        event = conn.execute(
            "SELECT * FROM events WHERE status = 'active' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if not event:
            print('[seed] No active event; aborting.')
            return

        for i in range(20):
            fn = random.choice(first_names)
            ln = random.choice(last_names)
            # Generate synthetic (Luhn-valid) test SA IDs
            base = (
                f'9{random.randint(0, 9)}'
                + f'{random.randint(1, 12):02d}'
                + f'{random.randint(1, 28):02d}'
                + f'{random.randint(1000, 9999)}'
                + '08'
            )  # 12 digits
            # Compute Luhn check digit (standard Luhn from right)
            total = 0
            for idx, d in enumerate(reversed(base)):
                dv = int(d)
                if idx % 2 == 0:
                    dv *= 2
                    if dv > 9:
                        dv -= 9
                total += dv
            check = (10 - total % 10) % 10
            id_num = base + str(check)

            # Check for duplicate
            if conn.execute('SELECT 1 FROM registrations WHERE id_number = ?',
                            (id_num,)).fetchone():
                continue

            uid = generate_uid()
            conn.execute('''
                INSERT INTO registrations
                (uid, event_id, first_name, last_name, id_number, phone, email,
                 region, congregation, role, attendance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                uid, event['id'], fn, ln, id_num,
                f'08{random.randint(0,9)}{random.randint(1000000,9999999)}',
                f'{fn.lower()}.{ln.lower()}@example.com',
                random.choice(regions), random.choice(congregations),
                random.choice(roles),
                random.choice(['Full event', 'Day visitor – Day 1', 'Day visitor – Day 2'])
            ))

        count_after = conn.execute('SELECT COUNT(*) as c FROM registrations').fetchone()['c']
        print(f'[seed] Added {count_after - count_before} test registrations '
              f'(total: {count_after})')


if __name__ == '__main__':
    import sys

    if '--seed' in sys.argv:
        seed_test_data()
        sys.exit(0)

    print('\n' + '=' * 62)
    print('  🏛️  ZCC EVENT PLATFORM  —  PILOT  v1.0')
    print('=' * 62)
    print(f'  User Portal:   http://localhost:{Config.PORT}')
    print(f'  Admin Portal:  http://localhost:{Config.PORT}/admin')
    print(f'  Health Check:  http://localhost:{Config.PORT}/api/health')
    print('  ' + '-' * 58)
    print(f'  Admin login:   {Config.DEFAULT_ADMIN_USER} / {Config.DEFAULT_ADMIN_PASSWORD}')
    print(f'  Operator:      {Config.DEFAULT_OPERATOR_USER} / {Config.DEFAULT_OPERATOR_PASSWORD}')
    print('  ' + '-' * 58)
    print(f'  Database:      {Config.DB_PATH}')
    print(f'  Debug mode:    {"ON" if Config.DEBUG else "OFF"}')
    print('=' * 62 + '\n')
    print('  Press Ctrl+C to stop.\n')

    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
