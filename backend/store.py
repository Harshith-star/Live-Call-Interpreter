"""Atomic SQLite room admission with persistent seat claims and bounded capacity."""
import os
import hmac
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .security import digest, equal_hash, random_secret

DB = os.environ.get('PS1_DB', '/tmp/ps1.db')
MAX_ROOMS = int(os.environ.get('MAX_ACTIVE_ROOMS', '2'))
ROOM_TTL_SECONDS = int(os.environ.get('ROOM_TTL_SECONDS', '3600'))


def connection():
    db = os.environ.get('PS1_DB', DB)
    if db != ':memory:':
        Path(db).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA busy_timeout=10000')
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS rooms (
            id TEXT PRIMARY KEY, invite_hash TEXT NOT NULL, created_at REAL NOT NULL,
            expires_at REAL NOT NULL, closed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS worker_health (
            id INTEGER PRIMARY KEY CHECK(id=1), ready INTEGER NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rate_windows (
            ip_key TEXT NOT NULL, action TEXT NOT NULL, window_start INTEGER NOT NULL,
            count INTEGER NOT NULL, PRIMARY KEY(ip_key, action, window_start)
        );
        CREATE TABLE IF NOT EXISTS seats (
            room_id TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('host','guest')),
            session_hash TEXT NOT NULL UNIQUE, identity TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, language TEXT NOT NULL CHECK(language IN ('en','hi')),
            revoked INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(room_id, role),
            FOREIGN KEY(room_id) REFERENCES rooms(id)
        );
        CREATE TABLE IF NOT EXISTS seat_accounts (
            session_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL
        );
    ''')
    columns = {row['name'] for row in conn.execute('PRAGMA table_info(rooms)')}
    if 'last_active_at' not in columns:
        try:
            conn.execute('ALTER TABLE rooms ADD COLUMN last_active_at REAL NOT NULL DEFAULT 0')
        except sqlite3.OperationalError as exc:
            if 'duplicate column' not in str(exc).lower():
                raise
        conn.execute('UPDATE rooms SET last_active_at=created_at WHERE last_active_at=0')
    return conn


@contextmanager
def transaction():
    c = connection()
    try:
        c.execute('BEGIN IMMEDIATE')
        yield c
        c.execute('COMMIT')
    except Exception:
        c.execute('ROLLBACK')
        raise
    finally:
        c.close()


class AdmissionError(Exception):
    def __init__(self, code: str, status: int):
        self.code, self.status = code, status


def _current_room(c, room_id):
    room = c.execute('SELECT * FROM rooms WHERE id=?', (room_id,)).fetchone()
    if not room or room['closed'] or room['expires_at'] <= time.time():
        raise AdmissionError('room_expired_or_missing', 404)
    return room


def _seat_dict(seat):
    return {'identity': seat['identity'], 'role': seat['role'],
            'language': seat['language'], 'name': seat['name']}


def create_room(name, language):
    with transaction() as c:
        now = time.time()
        active = c.execute('SELECT count(*) FROM rooms WHERE closed=0 AND expires_at>?', (now,)).fetchone()[0]
        if active >= int(os.environ.get('MAX_ACTIVE_ROOMS', MAX_ROOMS)):
            raise AdmissionError('server_busy', 429)
        room_id = uuid.uuid4().hex
        invite = random_secret(24)
        session = random_secret(32)
        identity = 'h-' + uuid.uuid4().hex
        c.execute('INSERT INTO rooms (id,invite_hash,created_at,expires_at,closed,last_active_at) VALUES (?,?,?,?,0,?)',
                  (room_id, digest(invite), now, now + int(os.environ.get('ROOM_TTL_SECONDS', ROOM_TTL_SECONDS)), now))
        c.execute('INSERT INTO seats VALUES (?,?,?,?,?, ?,0)', (room_id, 'host', digest(session), identity, name, language))
        return {'room_id': room_id, 'invite_secret': invite, 'session_secret': session,
                'seat': {'identity': identity, 'role': 'host', 'name': name, 'language': language}}


def join_room(room_id, name, language, invite_secret=None, session_secret=None):
    with transaction() as c:
        room = _current_room(c, room_id)
        if session_secret:
            seat = c.execute('SELECT * FROM seats WHERE room_id=? AND session_hash=? AND revoked=0',
                             (room_id, digest(session_secret))).fetchone()
            if not seat:
                raise AdmissionError('session_revoked', 403)
            c.execute('UPDATE rooms SET last_active_at=? WHERE id=?', (time.time(), room_id))
            return {'session_secret': session_secret, 'seat': _seat_dict(seat)}
        if not invite_secret or not equal_hash(invite_secret, room['invite_hash']):
            raise AdmissionError('invalid_invite', 403)
        seat = c.execute("SELECT * FROM seats WHERE room_id=? AND role='guest'", (room_id,)).fetchone()
        if seat:
            raise AdmissionError('room_full', 409)
        session = random_secret(32)
        identity = 'g-' + uuid.uuid4().hex
        c.execute('INSERT INTO seats VALUES (?,?,?,?,?, ?,0)', (room_id, 'guest', digest(session), identity, name, language))
        c.execute('UPDATE rooms SET last_active_at=? WHERE id=?', (time.time(), room_id))
        return {'session_secret': session, 'seat': {'identity': identity, 'role': 'guest', 'name': name, 'language': language}}


def get_session(room_id, session_secret):
    with connection() as c:
        _current_room(c, room_id)
        seat = c.execute('SELECT * FROM seats WHERE room_id=? AND session_hash=? AND revoked=0',
                         (room_id, digest(session_secret))).fetchone()
        if seat is None:
            raise AdmissionError('session_revoked', 403)
        return _seat_dict(seat)


def get_analytics_session(room_id, session_secret):
    """Read-only access to saved diagnostics for up to 7 days after a call ends.
    Revoked membership no longer gives media access, but retains export rights.
    """
    with connection() as c:
        room = c.execute('SELECT * FROM rooms WHERE id=?', (room_id,)).fetchone()
        if not room or room['expires_at'] + 7*86400 < time.time():
            raise AdmissionError('diagnostics_expired_or_missing', 404)
        seat = c.execute('SELECT * FROM seats WHERE room_id=? AND session_hash=?',
                         (room_id, digest(session_secret))).fetchone()
        if not seat:
            raise AdmissionError('session_revoked', 403)
        return _seat_dict(seat)


def close_room(room_id, session_secret):
    with transaction() as c:
        _current_room(c, room_id)
        seat = c.execute('SELECT * FROM seats WHERE room_id=? AND session_hash=? AND revoked=0', (room_id, digest(session_secret))).fetchone()
        if not seat:
            raise AdmissionError('session_revoked', 403)
        # A private two-person conversation ends when either person leaves.
        # Never keep a legitimate participant in an old media room after revocation.
        c.execute('UPDATE rooms SET closed=1 WHERE id=?', (room_id,))
        c.execute('UPDATE seats SET revoked=1 WHERE room_id=?', (room_id,))
        return {'closed': True}


def live_rooms():
    with connection() as c:
        now = time.time()
        rooms = c.execute('SELECT id FROM rooms WHERE closed=0 AND expires_at>?', (now,)).fetchall()
        return [{'room_id': r['id'], 'seats': [dict(s) for s in c.execute(
            'SELECT role, identity, name, language, revoked FROM seats WHERE room_id=?', (r['id'],)).fetchall() if not s['revoked']]}
            for r in rooms]


def guest_identity_for_room(room_id):
    with connection() as c:
        s = c.execute("SELECT identity FROM seats WHERE room_id=? AND role='guest' AND revoked=0", (room_id,)).fetchone()
        return s['identity'] if s else None


def revoke_guest(room_id, host_secret):
    with transaction() as c:
        _current_room(c, room_id)
        s = c.execute("SELECT session_hash FROM seats WHERE room_id=? AND role='host' AND revoked=0", (room_id,)).fetchone()
        if not s or not hmac.compare_digest(digest(host_secret), s['session_hash']):
            raise AdmissionError('forbidden', 403)
        g = c.execute("SELECT identity FROM seats WHERE room_id=? AND role='guest' AND revoked=0", (room_id,)).fetchone()
        if g:
            c.execute('UPDATE rooms SET closed=1 WHERE id=?', (room_id,))
            c.execute('UPDATE seats SET revoked=1 WHERE room_id=?', (room_id,))
        return g['identity'] if g else None


def room_presence(room_id, has_people, observed_at):
    """Only authoritative SFU observations may expire an abandoned room.

    Join touches last_active_at, so a join racing an empty SFU snapshot survives.
    """
    with transaction() as c:
        row = c.execute('SELECT * FROM rooms WHERE id=?', (room_id,)).fetchone()
        if not row:
            return False
        if row['closed'] or row['expires_at'] <= observed_at:
            close = True
        elif has_people:
            c.execute('UPDATE rooms SET last_active_at=MAX(last_active_at,?) WHERE id=?', (observed_at,room_id))
            return False
        else:
            close = row['last_active_at'] <= observed_at - 120
        if close:
            c.execute('UPDATE rooms SET closed=1 WHERE id=?', (room_id,))
            c.execute('UPDATE seats SET revoked=1 WHERE room_id=?', (room_id,))
        return close


def throttle(ip_key: str, action: str, *, limit=12, window_seconds=60):
    """Atomic, fixed-window IP bucket. Hash source address before calling."""
    now = int(time.time())
    bucket = now // window_seconds
    with transaction() as c:
        c.execute('DELETE FROM rate_windows WHERE window_start<?', (bucket - 3,))
        row = c.execute('SELECT count FROM rate_windows WHERE ip_key=? AND action=? AND window_start=?',
                        (ip_key, action, bucket)).fetchone()
        if row and row['count'] >= limit:
            raise AdmissionError('rate_limited', 429)
        c.execute('INSERT INTO rate_windows (ip_key, action, window_start, count) '
                  'VALUES (?, ?, ?, 1) '
                  'ON CONFLICT(ip_key, action, window_start) '
                  'DO UPDATE SET count=count+1', (ip_key, action, bucket))


def set_worker_heartbeat(ready: bool):
    with transaction() as c:
        c.execute('INSERT INTO worker_health (id, ready, updated_at) VALUES (1, ?, ?) '
                  'ON CONFLICT(id) DO UPDATE SET ready=excluded.ready, updated_at=excluded.updated_at',
                  (int(ready), time.time()))


def get_worker_status():
    with connection() as c:
        row = c.execute('SELECT ready, updated_at FROM worker_health WHERE id=1').fetchone()
        if not row or time.time() - row['updated_at'] > 12:
            return 'offline'
        return 'ready' if row['ready'] else 'models_unavailable'
