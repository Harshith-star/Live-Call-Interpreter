"""PS1 admission / LiveKit token API; never handles raw speech audio."""
import os
import secrets
import logging
import httpx
import hashlib
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Header, HTTPException, Request, Depends
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import store, metrics
from .security import issue_livekit_token, issue_room_admin_token, issue_participant_admin_token
from .lifecycle import monitor_rooms, delete_media_room
from .http_limits import RequestLimits
from .accounts import require_account, verify_room_proof, bind_session

@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(monitor_rooms())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


app = FastAPI(title='PS1 Live Interpreter', docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(RequestLimits)
LOG = logging.getLogger('ps1.api')


class NewRoom(BaseModel):
    name: str = Field(default='Host', min_length=1, max_length=48)
    language: str = Field(pattern='^(en|hi)$')
    bot_proof: dict | None = None


class JoinRoom(NewRoom):
    invite_secret: str | None = Field(default=None, max_length=200)
    session_secret: str | None = Field(default=None, max_length=200)


class Session(BaseModel):
    session_secret: str = Field(min_length=20, max_length=200)


def bad(error):
    raise HTTPException(error.status, detail=error.code)


def limit_action(request: Request, action: str):
    # Retain only secret-keyed address hashes, not client IPs, in SQLite.
    key = os.environ.get('INTERNAL_WORKER_KEY', 'development-only-throttle')
    # Caddy overwrites this header. The API has no published host port.
    address = request.headers.get('x-ps1-client-ip') or (request.client.host if request.client else 'unknown')
    raw = (key + ':' + address).encode()
    ip_hash = hashlib.sha256(raw).hexdigest()
    store.throttle(ip_hash, action, limit=10 if action=='create' else 25)


def limit_session(secret, action, limit):
    store.throttle(hashlib.sha256(secret.encode()).hexdigest(), action, limit=limit)


def rtc_url(request: Request) -> str:
    override = os.environ.get('PUBLIC_LIVEKIT_URL', '').strip()
    if override:
        return override
    hostname = request.url.hostname or 'localhost'
    return ('wss' if request.url.scheme == 'https' else 'ws') + f'://{hostname}:7880'


def issue(room_id, result, request):
    seat = result['seat']
    return {
        'room_id': room_id, 'seat': seat, 'session_secret': result['session_secret'],
        'livekit_url': rtc_url(request),
        'livekit_token': issue_livekit_token(room_id, seat['identity'], seat['name']),
    }


@app.get('/api/health')
def health():
    try:
        store.connection().close()
        return {'ok': True, 'service': 'control-plane', 'ai_status': store.get_worker_status()}
    except Exception:
        raise HTTPException(503, 'database_unavailable')


@app.post('/api/rooms', status_code=201, dependencies=[Depends(require_account)])
async def create(body: NewRoom, request: Request):
    try:
        limit_action(request, 'create')
        store.throttle(request.state.account_id, 'account_create', limit=5)
        await verify_room_proof(body.bot_proof)
        r = store.create_room(body.name.strip(), body.language)
        bind_session(r['session_secret'], request.state.account_id)
        data = issue(r['room_id'], r, request)
        base = os.environ.get('PS1_PUBLIC_BASE_URL', '').rstrip('/') or str(request.base_url).rstrip('/')
        data['invite_url'] = f'{base}/?{urlencode({"room": r["room_id"]})}#invite={r["invite_secret"]}'
        return data
    except store.AdmissionError as e:
        bad(e)


@app.post('/api/rooms/{room_id}/join', dependencies=[Depends(require_account)])
def join(room_id: str, body: JoinRoom, request: Request):
    try:
        limit_action(request, 'join')
        result = store.join_room(room_id, body.name.strip(), body.language, body.invite_secret, body.session_secret)
        bind_session(result['session_secret'], request.state.account_id)
        return issue(room_id, result, request)
    except store.AdmissionError as e:
        bad(e)


@app.post('/api/rooms/{room_id}/refresh', dependencies=[Depends(require_account)])
def refresh(room_id: str, body: Session, request: Request):
    try:
        seat = store.get_session(room_id, body.session_secret)
        limit_session(body.session_secret, 'refresh', 30)
        return issue(room_id, {'seat': seat, 'session_secret': body.session_secret}, request)
    except store.AdmissionError as e:
        bad(e)


@app.post('/api/rooms/{room_id}/leave', dependencies=[Depends(require_account)])
async def leave(room_id: str, body: Session):
    try:
        result = store.close_room(room_id, body.session_secret)
        if result['closed']:
            # Deleting the SFU room disconnects both active peers (not just DB seats).
            try:
                await delete_media_room(room_id)
            except Exception as exc:
                LOG.warning('SFU room close unreachable: %s', type(exc).__name__)
        return result
    except store.AdmissionError as e:
        bad(e)


async def remove_participant(room_id: str, identity: str):
    try:
        async with httpx.AsyncClient(timeout=2.5) as http:
            result = await http.post(os.environ.get('INTERNAL_LIVEKIT_HTTP', 'http://127.0.0.1:7880') +
                '/twirp/livekit.RoomService/RemoveParticipant',
                headers={'Authorization': 'Bearer ' + issue_participant_admin_token(room_id)},
                json={'room':room_id,'identity':identity})
            result.raise_for_status()
    except Exception as exc:
        LOG.warning('SFU participant remove failed: %s', type(exc).__name__)


class RevokeGuest(Session):
    pass


@app.post('/api/rooms/{room_id}/remove-guest', dependencies=[Depends(require_account)])
async def kick_guest(room_id: str, body: RevokeGuest):
    try:
        guest_identity = store.revoke_guest(room_id, body.session_secret)
        if guest_identity:
            try:
                await delete_media_room(room_id)
            except httpx.HTTPError:
                LOG.warning('Room deletion queued for reconciliation')
        return {'removed': bool(guest_identity)}
    except store.AdmissionError as e:
        bad(e)


class WorkerHeartbeat(BaseModel):
    ready: bool


@app.post('/internal/heartbeat')
def worker_heartbeat(body: WorkerHeartbeat, x_worker_key: str | None = Header(None)):
    expected = os.environ.get('INTERNAL_WORKER_KEY', '')
    if len(expected) < 24 or not x_worker_key or not secrets.compare_digest(x_worker_key, expected):
        raise HTTPException(403, 'forbidden')
    store.set_worker_heartbeat(body.ready)
    return {'ok': True}


@app.get('/internal/rooms')
def worker_rooms(x_worker_key: str | None = Header(None)):
    expected = os.environ.get('INTERNAL_WORKER_KEY', '')
    if len(expected) < 24 or not x_worker_key or not secrets.compare_digest(x_worker_key, expected):
        raise HTTPException(403, 'forbidden')
    return {'rooms': store.live_rooms()}


@app.get('/api/config')
def config():
    return {'max_rooms': int(os.environ.get('MAX_ACTIVE_ROOMS', '2')),
            'target_caption_p95_ms': 3000, 'languages': ['en', 'hi'],
            'translation_engine': os.environ.get('TRANSLATION_ENGINE', 'argos'),
            'speech_engine': os.environ.get('ASR_MODEL', 'base')}


@app.get('/')
def index():
    f = Path(os.environ.get('STATIC_DIR', '/app/static')) / 'index.html'
    if f.exists():
        return FileResponse(f)
    return {'ok': True, 'frontend': 'run Vite dev server on port 5173'}


# --- Latency diagnostic API ---------------------------------------------------
class MetricSample(BaseModel):
    metric: str = Field(min_length=1, max_length=80)
    value: float
    observed_at_ms: int | None = None
    event_id: str = Field(default='', max_length=100)
    context: dict = Field(default_factory=dict)

class MetricBatch(BaseModel):
    session_secret: str = Field(min_length=20, max_length=200)
    samples: list[MetricSample] = Field(max_length=60)


@app.get('/api/time')
def time_sync():
    import time
    return {'server_time_ms': int(time.time() * 1000)}


@app.post('/api/rooms/{room_id}/metrics', dependencies=[Depends(require_account)])
def record_client_metrics(room_id: str, body: MetricBatch):
    try:
        seat = store.get_session(room_id, body.session_secret)
        limit_session(body.session_secret, 'metrics', 60)
        metrics.put(room_id, seat['identity'], [s.model_dump() for s in body.samples])
        return {'saved': len(body.samples)}
    except store.AdmissionError as e:
        bad(e)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post('/api/rooms/{room_id}/metrics/summary', dependencies=[Depends(require_account)])
def metric_summary(room_id: str, body: Session):
    try:
        store.get_analytics_session(room_id, body.session_secret)
        limit_session(body.session_secret, 'summary', 60)
        return metrics.summarize(room_id)
    except store.AdmissionError as e:
        bad(e)


@app.post('/api/rooms/{room_id}/metrics/export', dependencies=[Depends(require_account)])
def metric_export(room_id: str, body: Session):
    try:
        store.get_analytics_session(room_id, body.session_secret)
        limit_session(body.session_secret, 'export', 6)
        return Response(metrics.export_csv(room_id), media_type='text/csv',
                        headers={'Content-Disposition':f'attachment; filename="ps1-diagnostics-{room_id[:8]}.csv"',
                                 'Cache-Control':'no-store'})
    except store.AdmissionError as e:
        bad(e)


@app.post('/api/rooms/{room_id}/metrics/export-json', dependencies=[Depends(require_account)])
def metric_export_json(room_id: str, body: Session):
    try:
        store.get_analytics_session(room_id, body.session_secret)
        limit_session(body.session_secret, 'export', 6)
        return Response(metrics.export_json(room_id),media_type='application/json',
                        headers={'Content-Disposition':f'attachment; filename="ps1-diagnostics-{room_id[:8]}.json"',
                                 'Cache-Control':'no-store'})
    except store.AdmissionError as e:
        bad(e)


class WorkerMetricBatch(BaseModel):
    room_id: str = Field(min_length=1, max_length=100)
    samples: list[MetricSample] = Field(max_length=60)


@app.post('/internal/metrics')
def record_worker_metrics(body: WorkerMetricBatch, x_worker_key: str | None = Header(None)):
    expected = os.environ.get('INTERNAL_WORKER_KEY', '')
    if len(expected) < 24 or not x_worker_key or not secrets.compare_digest(x_worker_key, expected):
        raise HTTPException(403, 'forbidden')
    # Internal metrics may arrive shortly after the room is closed.
    with store.connection() as c:
        if not c.execute('SELECT 1 FROM rooms WHERE id=?', (body.room_id,)).fetchone():
            raise HTTPException(404,'room_missing')
    try:
        metrics.put(body.room_id, 'caption-worker', [s.model_dump() for s in body.samples])
        return {'saved':len(body.samples)}
    except ValueError as e:
        raise HTTPException(422,str(e))
