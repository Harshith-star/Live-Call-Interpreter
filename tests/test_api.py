import concurrent.futures
import os
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from backend import store
from backend.app import app


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setenv('PS1_DB', str(tmp_path / 'rooms.sqlite'))
    monkeypatch.setenv('LIVEKIT_API_KEY', 'testing-key')
    monkeypatch.setenv('LIVEKIT_API_SECRET', 'testing-secret-is-long-enough-and-more-and-more')
    monkeypatch.setenv('INTERNAL_WORKER_KEY', 'worker-secret-is-long-enough-123')
    monkeypatch.setenv('MAX_ACTIVE_ROOMS', '2')


def create(client, name='Test host', lang='en'):
    r = client.post('/api/rooms',json={'name':name,'language':lang})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_claim_refresh_and_expire():
    client=TestClient(app)
    host=create(client)
    assert '#' in host['invite_url']
    assert host['seat']['role']=='host'
    claims=jwt.decode(host['livekit_token'], 'testing-secret-is-long-enough-and-more-and-more', algorithms=['HS256'], options={'verify_aud':False})
    assert claims['video']['room']==host['room_id']
    assert claims['video']['canPublishSources']==['microphone']
    refresh=client.post(f"/api/rooms/{host['room_id']}/refresh",json={'session_secret':host['session_secret']})
    assert refresh.status_code==200
    assert refresh.json()['seat']['identity']==host['seat']['identity']
    assert client.post(f"/api/rooms/{host['room_id']}/join", json={'name':'Attacker','language':'hi','invite_secret':'wrong'}).status_code==403


def test_two_seat_admission_and_role_pinning():
    client=TestClient(app)
    h=create(client)
    room=h['room_id'];invite=h['invite_url'].split('#invite=')[1]
    guest=client.post(f'/api/rooms/{room}/join',json={'name':'Guest','language':'hi','invite_secret':invite})
    assert guest.status_code==200
    g=guest.json()
    assert g['seat']['role']=='guest'
    assert client.post(f'/api/rooms/{room}/join',json={'name':'Extra','language':'en','invite_secret':invite}).status_code==409
    rejoin=client.post(f'/api/rooms/{room}/join',json={'name':'Changed language','language':'en','session_secret':g['session_secret']})
    assert rejoin.status_code==200
    assert rejoin.json()['seat']['language']=='hi'  # pinned across reconnection
    assert rejoin.json()['seat']['identity']==g['seat']['identity']


def test_two_concurrent_calls_limit():
    c=TestClient(app)
    first=create(c)
    create(c)
    third=c.post('/api/rooms',json={'name':'third','language':'hi'})
    assert third.status_code==429
    assert third.json()['detail']=='server_busy'
    assert c.post(f"/api/rooms/{first['room_id']}/leave",json={'session_secret':first['session_secret']}).status_code==200
    create(c)


def test_atomic_seat_claim_under_race():
    h=store.create_room('host','en')
    def attempt(i):
        try:
            return store.join_room(h['room_id'],f'g{i}','hi', invite_secret=h['invite_secret'])['seat']['identity']
        except store.AdmissionError as e:
            return e.code
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        results=list(executor.map(attempt,range(6)))
    assert results.count('room_full')==5
    assert len([r for r in results if r!='room_full'])==1


def test_guest_cannot_access_other_room():
    c=TestClient(app)
    a=create(c);b=create(c)
    assert c.post(f"/api/rooms/{b['room_id']}/refresh",json={'session_secret':a['session_secret']}).status_code==403


def test_worker_key_restricted():
    c=TestClient(app)
    assert c.get('/internal/rooms').status_code==403
    create(c)
    r=c.get('/internal/rooms',headers={'X-Worker-Key':'worker-secret-is-long-enough-123'})
    assert r.status_code==200
    assert len(r.json()['rooms'])==1


def test_leaving_guest_does_not_reopen_invite():
    c=TestClient(app)
    h=create(c); room=h['room_id']; invite=h['invite_url'].split('#invite=')[1]
    g=c.post(f'/api/rooms/{room}/join',json={'name':'G','language':'hi','invite_secret':invite}).json()
    c.post(f'/api/rooms/{room}/leave',json={'session_secret':g['session_secret']})
    assert c.post(f'/api/rooms/{room}/join',json={'name':'Other','language':'hi','invite_secret':invite}).status_code==404
