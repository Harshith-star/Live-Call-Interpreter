import asyncio
import time
import jwt
import pytest
from fastapi.testclient import TestClient
from backend import store, accounts
from backend.app import app
from backend.security import issue_participant_admin_token, issue_room_admin_token

pytestmark = pytest.mark.real_auth

@pytest.fixture(autouse=True)
def env(tmp_path,monkeypatch):
    monkeypatch.setenv('PS1_DB',str(tmp_path/'security.sqlite'))
    monkeypatch.setenv('LIVEKIT_API_KEY','testing-key')
    monkeypatch.setenv('LIVEKIT_API_SECRET','test-secret-longer-than-thirty-two-bytes')

def test_anonymous_cannot_allocate_or_join():
    c=TestClient(app)
    assert c.post('/api/rooms',json={'language':'en'}).status_code==401
    assert c.post('/api/rooms/unknown/join',json={'language':'hi','invite_secret':'x'}).status_code==401

def test_stolen_room_secret_cannot_cross_accounts(monkeypatch):
    h=store.create_room('Host','en');accounts.bind_session(h['session_secret'],'owner')
    async def other(cookie): return 'different-account'
    monkeypatch.setattr(accounts,'lookup_account',other)
    c=TestClient(app)
    for action in ('refresh','leave','remove-guest','metrics/export-json'):
        assert c.post(f'/api/rooms/{h["room_id"]}/{action}',json={'session_secret':h['session_secret']}).status_code==403

def test_bounds_and_origin_are_checked_before_auth(monkeypatch):
    monkeypatch.setenv('PS1_PUBLIC_BASE_URL','http://testserver')
    c=TestClient(app)
    assert c.post('/api/rooms',json={'language':'en'},headers={'origin':'https://evil.example'}).status_code==403
    assert c.post('/api/rooms',content='x'*65537,headers={'content-type':'application/json'}).status_code==413
    assert c.post('/api/rooms',content='x',headers={'content-type':'text/plain'}).status_code==415
    assert c.get('/api/health',headers={'host':'evil.example'}).status_code==400

def test_empty_room_grace_and_live_room_retention():
    h=store.create_room('Host','en');rid=h['room_id']
    now=time.time()
    assert store.room_presence(rid,False,now+60) is False
    assert store.room_presence(rid,True,now+119) is False
    assert store.room_presence(rid,False,now+150) is False
    assert store.room_presence(rid,False,now+240) is True

def test_admin_grants_are_correct_and_scoped():
    decode=lambda token:jwt.decode(token,options={'verify_signature':False})['video']
    assert decode(issue_participant_admin_token('room-A'))=={'roomAdmin':True,'room':'room-A'}
    assert decode(issue_room_admin_token('room-A'))=={'roomCreate':True}

def test_auth_outage_is_not_anonymous_access(monkeypatch):
    import httpx
    async def fail(*args,**kwargs):raise httpx.ConnectError('unreachable')
    monkeypatch.setattr(httpx.AsyncClient,'get',fail)
    c=TestClient(app)
    assert c.post('/api/rooms',json={'language':'en'},headers={'cookie':'fake=token'}).status_code==503
