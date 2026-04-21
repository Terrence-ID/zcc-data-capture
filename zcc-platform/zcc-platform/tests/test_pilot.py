"""
ZCC Backend — End-to-end pilot test suite.
Tests every API endpoint, validation rule, and permission boundary.

Run: python3 tests/test_pilot.py
"""
import os, sys, json

# Make backend importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Use a temp DB for tests
os.environ['ZCC_DB_PATH'] = '/tmp/zcc_test.db'
if os.path.exists('/tmp/zcc_test.db'):
    os.remove('/tmp/zcc_test.db')

from backend import create_app, init_db

init_db()
app = create_app()
app.config['TESTING'] = True
client = app.test_client()

passed = 0
failed = 0

def section(name):
    print(f"\n{'═'*62}\n  {name}\n{'═'*62}")

def check(label, condition, detail=''):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✓ {label}")
    else:
        failed += 1
        print(f"  ✗ {label}  {detail}")

def assert_eq(label, actual, expected):
    check(f"{label}: {actual}", actual == expected,
          f"(expected {expected}, got {actual})")


# ════════════════════════════════════════════════════════════════
section("HEALTH CHECK")
r = client.get('/api/health')
assert_eq("HTTP 200", r.status_code, 200)
check("status is 'ok'", r.get_json()['status'] == 'ok')
check("version present", 'version' in r.get_json())


# ════════════════════════════════════════════════════════════════
section("STATIC PAGES")
r = client.get('/')
assert_eq("User portal HTTP", r.status_code, 200)
check("user portal contains ZCC logo", b'viewBox="0 0 100 100"' in r.data)
check("user portal has form", b'id="firstName"' in r.data)

r = client.get('/admin')
assert_eq("Admin portal HTTP", r.status_code, 200)
check("admin portal has login form", b'login-screen' in r.data)


# ════════════════════════════════════════════════════════════════
section("PUBLIC — ACTIVE EVENT")
r = client.get('/api/events/active')
assert_eq("HTTP", r.status_code, 200)
event = r.get_json()
check(f"event loaded: '{event['name']}'", 'Easter' in event['name'])
check("venue set", 'Moria' in (event.get('venue') or ''))


# ════════════════════════════════════════════════════════════════
section("VALIDATION — INVALID ID (not 13 digits)")
r = client.post('/api/register', json={
    "first_name": "X", "last_name": "Y", "id_number": "123",
    "phone": "0820001111", "region": "Gauteng", "congregation": "C",
    "role": "General Member", "attendance": "Full event"
})
assert_eq("HTTP 400", r.status_code, 400)
data = r.get_json()
check("error field returned", 'fields' in data)
check("id_number flagged", 'id_number' in data['fields'])


section("VALIDATION — INVALID ID (bad checksum)")
r = client.post('/api/register', json={
    "first_name": "X", "last_name": "Y",
    "id_number": "9001015800080",  # checksum fails (valid is 9001015800088)
    "phone": "0820001111", "region": "Gauteng", "congregation": "C",
    "role": "General Member", "attendance": "Full event"
})
assert_eq("HTTP 400", r.status_code, 400)
check("checksum rejected", 'id_number' in r.get_json().get('fields', {}))


section("VALIDATION — INVALID PHONE")
r = client.post('/api/register', json={
    "first_name": "X", "last_name": "Y",
    "id_number": "9001015800088",
    "phone": "abc", "region": "Gauteng", "congregation": "C",
    "role": "General Member", "attendance": "Full event"
})
assert_eq("HTTP 400", r.status_code, 400)
check("phone flagged", 'phone' in r.get_json().get('fields', {}))


section("VALIDATION — INVALID REGION")
r = client.post('/api/register', json={
    "first_name": "X", "last_name": "Y",
    "id_number": "9001015800088", "phone": "0820001111",
    "region": "Atlantis", "congregation": "C",
    "role": "General Member", "attendance": "Full event"
})
assert_eq("HTTP 400", r.status_code, 400)
check("region flagged", 'region' in r.get_json().get('fields', {}))


section("VALIDATION — INVALID ROLE")
r = client.post('/api/register', json={
    "first_name": "X", "last_name": "Y",
    "id_number": "9001015800088", "phone": "0820001111",
    "region": "Gauteng", "congregation": "C",
    "role": "Supreme Leader", "attendance": "Full event"
})
assert_eq("HTTP 400", r.status_code, 400)


# ════════════════════════════════════════════════════════════════
section("PUBLIC — VALID REGISTRATION")
# Reset rate limiter (validation tests above consumed the budget)
from backend.rate_limit import limiter
limiter._buckets.clear()

payload = {
    "first_name": "Sipho", "last_name": "Nkosi",
    "id_number": "9001015800088", "phone": "082 000 1111",
    "email": "sipho@example.com",
    "region": "Gauteng", "congregation": "Soshanguve Circuit 4",
    "role": "Choir Member", "attendance": "Full event"
}
r = client.post('/api/register', json=payload)
assert_eq("HTTP 200", r.status_code, 200)
data = r.get_json()
check("success=true", data.get('success') is True)
reg = data['registration']
uid = reg['uid']
check(f"UID format correct: {uid}", uid.startswith('ZCC-'))
assert_eq("first name", reg['first_name'], "Sipho")
check("phone cleaned (no spaces)", reg['phone'] == '0820001111')
assert_eq("not checked in yet", reg['checked_in'], 0)


section("PUBLIC — DUPLICATE ID BLOCKED")
r = client.post('/api/register', json=payload)
assert_eq("HTTP 409", r.status_code, 409)
check("existing_uid returned", 'existing_uid' in r.get_json())


section("PUBLIC — LOOKUP WITH MASKED ID")
r = client.get(f'/api/registration/{uid}')
assert_eq("HTTP 200", r.status_code, 200)
data = r.get_json()
check("ID is masked", '****' in data['id_number'])
check("event name joined in", data.get('event_name', '').startswith('Annual'))


# ════════════════════════════════════════════════════════════════
section("ADMIN AUTH — UNAUTHENTICATED BLOCKED")
r = client.get('/api/admin/stats')
assert_eq("HTTP 401", r.status_code, 401)


section("ADMIN AUTH — WRONG PASSWORD")
r = client.post('/api/admin/login', json={"username": "admin", "password": "wrong"})
assert_eq("HTTP 401", r.status_code, 401)


section("ADMIN AUTH — VALID LOGIN")
r = client.post('/api/admin/login', json={"username": "admin", "password": "zcc2025"})
assert_eq("HTTP 200", r.status_code, 200)
data = r.get_json()
check("success", data.get('success'))
assert_eq("role", data['user']['role'], 'admin')


section("ADMIN AUTH — SESSION CHECK")
r = client.get('/api/admin/me')
data = r.get_json()
check("authenticated", data.get('authenticated'))
assert_eq("username", data['user']['username'], 'admin')


# ════════════════════════════════════════════════════════════════
section("ADMIN — DASHBOARD STATS")
r = client.get('/api/admin/stats')
assert_eq("HTTP 200", r.status_code, 200)
stats = r.get_json()
assert_eq("total=1", stats['total_registrations'], 1)
assert_eq("checked_in=0", stats['checked_in'], 0)
check("by_region not empty", len(stats['by_region']) >= 1)
check("over_time array", isinstance(stats['over_time'], list))


# Add 2 more registrations for richer tests
for p in [
    {"first_name": "Thandi", "last_name": "Mokoena", "id_number": "8505120800180",
     "phone": "0731112222", "region": "Limpopo", "congregation": "Polokwane C1",
     "role": "Women's League", "attendance": "Full event"},
    {"first_name": "Johannes", "last_name": "Mabena", "id_number": "7712055800083",
     "phone": "0823334444", "region": "Gauteng", "congregation": "Mamelodi East",
     "role": "Bishop / Overseer", "attendance": "Day visitor – Day 1"},
]:
    client.post('/api/register', json=p)


section("ADMIN — LIST REGISTRATIONS")
r = client.get('/api/admin/registrations')
rows = r.get_json()
assert_eq("count=3", len(rows), 3)


section("ADMIN — SEARCH FILTER")
r = client.get('/api/admin/registrations?search=Thandi')
assert_eq("Thandi search", len(r.get_json()), 1)

r = client.get('/api/admin/registrations?search=9001015')
assert_eq("ID search", len(r.get_json()), 1)


section("ADMIN — REGION FILTER")
r = client.get('/api/admin/registrations?region=Gauteng')
assert_eq("Gauteng=2", len(r.get_json()), 2)


section("ADMIN — STATUS FILTER")
r = client.get('/api/admin/registrations?status=not_checked_in')
assert_eq("all pending (3)", len(r.get_json()), 3)


# ════════════════════════════════════════════════════════════════
section("ADMIN — CHECK-IN")
r = client.post(f'/api/admin/registration/{uid}/check-in')
assert_eq("HTTP 200", r.status_code, 200)
data = r.get_json()
check("success", data.get('success'))
assert_eq("checked_in=1", data['registration']['checked_in'], 1)
check("check_in_time set", data['registration']['check_in_time'] is not None)


section("ADMIN — CHECK-IN ALREADY CHECKED IN")
r = client.post(f'/api/admin/registration/{uid}/check-in')
assert_eq("HTTP 409", r.status_code, 409)
check("returns existing check-in time",
      r.get_json().get('registration', {}).get('check_in_time'))


section("ADMIN — STATS AFTER CHECK-IN")
stats = client.get('/api/admin/stats').get_json()
assert_eq("checked_in=1", stats['checked_in'], 1)
assert_eq("pending=2", stats['not_checked_in'], 2)


section("ADMIN — UNDO CHECK-IN")
r = client.post(f'/api/admin/registration/{uid}/undo-check-in')
assert_eq("HTTP 200", r.status_code, 200)
stats = client.get('/api/admin/stats').get_json()
assert_eq("checked_in=0 after undo", stats['checked_in'], 0)


section("ADMIN — CHECK-IN NOT FOUND")
r = client.post('/api/admin/registration/ZCC-FAKE-XX/check-in')
assert_eq("HTTP 404", r.status_code, 404)


# ════════════════════════════════════════════════════════════════
section("ADMIN — CSV EXPORT")
r = client.get('/api/admin/export')
assert_eq("HTTP 200", r.status_code, 200)
check("content-type is CSV", 'csv' in r.content_type)
csv = r.data.decode()
check("header row present", 'UID,First Name' in csv)
lines = csv.strip().split('\n')
assert_eq("3 data rows + 1 header", len(lines), 4)


# ════════════════════════════════════════════════════════════════
section("ADMIN — CREATE EVENT")
r = client.post('/api/admin/events', json={
    "name": "Youth Revival 2025",
    "venue": "Zion City Moria",
    "start_date": "2025-09-12",
    "end_date": "2025-09-14",
    "capacity": 2000,
    "status": "draft"
})
assert_eq("HTTP 200", r.status_code, 200)
assert_eq("name", r.get_json()['name'], "Youth Revival 2025")


section("ADMIN — LIST EVENTS")
events = client.get('/api/admin/events').get_json()
assert_eq("2 events", len(events), 2)


section("ADMIN — CREATE EVENT MISSING FIELDS")
r = client.post('/api/admin/events', json={"name": "Incomplete"})
assert_eq("HTTP 400", r.status_code, 400)


section("ADMIN — AUDIT LOG")
r = client.get('/api/admin/audit-log')
assert_eq("HTTP 200", r.status_code, 200)
log = r.get_json()
check(f"{len(log)} audit entries recorded", len(log) >= 3)
actions = {entry['action'] for entry in log}
check("login event logged", 'login' in actions)
check("check_in logged", 'check_in' in actions)


# ════════════════════════════════════════════════════════════════
section("ADMIN — LOGOUT & SESSION CLEAR")
r = client.post('/api/admin/logout')
assert_eq("HTTP 200", r.status_code, 200)
r = client.get('/api/admin/stats')
assert_eq("now unauthenticated", r.status_code, 401)


# ════════════════════════════════════════════════════════════════
section("OPERATOR ROLE — LIMITED PERMISSIONS")
client.post('/api/admin/login', json={"username": "operator", "password": "operator2025"})

r = client.get('/api/admin/registrations')
assert_eq("operator can list (200)", r.status_code, 200)

r = client.post(f'/api/admin/registration/{uid}/check-in')
assert_eq("operator can check in (200)", r.status_code, 200)

r = client.delete(f'/api/admin/registration/{uid}')
assert_eq("operator delete BLOCKED (403)", r.status_code, 403)

r = client.post('/api/admin/events', json={
    "name": "x", "start_date": "2025-01-01", "end_date": "2025-01-02"
})
assert_eq("operator event create BLOCKED (403)", r.status_code, 403)

r = client.get('/api/admin/audit-log')
assert_eq("operator audit BLOCKED (403)", r.status_code, 403)

client.post('/api/admin/logout')


# ════════════════════════════════════════════════════════════════
section("RATE LIMITING — REGISTRATION BURST")
# Default limit is 5/min. Burst 8 requests from same IP.
from backend.rate_limit import limiter
limiter._buckets.clear()  # reset

rate_limited_count = 0
for i in range(8):
    r = client.post('/api/register', json={
        "first_name": "Test", "last_name": f"User{i}",
        "id_number": "9001015800088",  # same duplicate ID is fine — we're measuring rate limiting
        "phone": "0820001111", "region": "Gauteng", "congregation": "C",
        "role": "General Member", "attendance": "Full event"
    })
    if r.status_code == 429:
        rate_limited_count += 1

check(f"rate limiter kicked in (429 received {rate_limited_count}x of 8)",
      rate_limited_count >= 1)


# ════════════════════════════════════════════════════════════════
print(f"\n{'═'*62}")
if failed == 0:
    print(f"  ✅  ALL {passed} TESTS PASSED")
else:
    print(f"  ❌  {failed} FAILED, {passed} PASSED")
print(f"{'═'*62}\n")

# Cleanup
if os.path.exists('/tmp/zcc_test.db'):
    os.remove('/tmp/zcc_test.db')

sys.exit(0 if failed == 0 else 1)
