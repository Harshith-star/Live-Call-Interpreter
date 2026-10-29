import csv
import io
import os

from fastapi.testclient import TestClient
import pytest

from backend.app import app
from backend import metrics


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv('PS1_DB', str(tmp_path/'telemetry.db'))
    monkeypatch.setenv('LIVEKIT_API_KEY', 'testing-key')
    monkeypatch.setenv('LIVEKIT_API_SECRET', 'testing-secret-is-long-enough-12345')
    monkeypatch.setenv('INTERNAL_WORKER_KEY', 'worker-secret-is-long-enough-123')
    monkeypatch.setenv('MAX_ACTIVE_ROOMS', '2')


def test_metrics_persist_after_room_closes_and_export_is_scoped():
    c=TestClient(app)
    host=c.post('/api/rooms',json={'name':'L','language':'hi'}).json()
    room=host['room_id']; secret=host['session_secret']
    r=c.post(f'/api/rooms/{room}/metrics',json={'session_secret':secret,'samples':[
        {'metric':'caption_endpoint_to_paint_ms','value':1200,'event_id':'segment-1'},
        {'metric':'caption_endpoint_to_paint_ms','value':1400,'event_id':'segment-2'},
        {'metric':'webrtc_jitter_ms','value':18.5},
    ]})
    assert r.status_code==200, r.text
    # Same segment is not logged twice after retries.
    assert c.post(f'/api/rooms/{room}/metrics',json={'session_secret':secret,'samples':[
        {'metric':'caption_endpoint_to_paint_ms','value':1200,'event_id':'segment-1'}]}).status_code==200
    summary=c.post(f'/api/rooms/{room}/metrics/summary',json={'session_secret':secret}).json()
    assert summary['samples']==3
    assert summary['metrics']['caption_endpoint_to_paint_ms']['count']==2
    assert summary['metrics']['caption_endpoint_to_paint_ms']['p95']==1390
    denied=c.post(f'/api/rooms/{room}/metrics/export',json={'session_secret':'bad-session-secret-xxxxxxxxxxxxxxxxxxxxxxxxxx'})
    assert denied.status_code==403
    assert c.post(f'/api/rooms/{room}/leave',json={'session_secret':secret}).status_code==200
    exported=c.post(f'/api/rooms/{room}/metrics/export',json={'session_secret':secret})
    assert exported.status_code==200
    rows=list(csv.DictReader(io.StringIO(exported.text)))
    assert len(rows)==3
    assert rows[0]['metric']=='caption_endpoint_to_paint_ms'
    assert c.post(f'/api/rooms/{room}/metrics',json={'session_secret':secret,'samples':[]}).status_code==404


def test_worker_metrics_auth_and_invalid_values():
    c=TestClient(app)
    h=c.post('/api/rooms',json={'name':'H','language':'en'}).json()
    url='/internal/metrics'
    body={'room_id':h['room_id'],'samples':[{'metric':'caption_asr_ms','value':88,'event_id':'segment1'}]}
    assert c.post(url,json=body).status_code==403
    assert c.post(url,json=body,headers={'X-Worker-Key':'worker-secret-is-long-enough-123'}).status_code==200
    bad={'room_id':h['room_id'],'samples':[{'metric':'anything_else','value':9}]}
    assert c.post(url,json=bad,headers={'X-Worker-Key':'worker-secret-is-long-enough-123'}).status_code==422
    assert c.get('/api/time').status_code==200
