import json

import pytest
from fastapi.testclient import TestClient
from backend.app import app
from backend import store
from backend.metrics import percentile
from worker.segmentation import Segmenter,FRAME_BYTES
from worker.inference import FairInference
from scripts.analyze_caption_trace import summarize

@pytest.fixture(autouse=True)
def env(tmp_path,monkeypatch):
    monkeypatch.setenv('PS1_DB', str(tmp_path/'upgrade.db'))
    monkeypatch.setenv('LIVEKIT_API_KEY','testing-key')
    monkeypatch.setenv('LIVEKIT_API_SECRET','testing-secret-is-long-enough-and-more')
    monkeypatch.setenv('INTERNAL_WORKER_KEY','worker-secret-is-long-enough-123')
    monkeypatch.setenv('MAX_ACTIVE_ROOMS','2')


def test_model_selector_is_exposed_with_safe_default():
    with TestClient(app) as client:
        cfg=client.get('/api/config').json()
        assert cfg['translation_engine']=='argos'
        assert cfg['max_rooms']==2


def test_json_export_and_directional_metrics_after_close():
    c=TestClient(app)
    h=c.post('/api/rooms',json={'name':'A','language':'en'}).json()
    room=h['room_id'];session=h['session_secret']
    assert c.post(f'/api/rooms/{room}/metrics',json={'session_secret':session,'samples':[
        {'metric':'caption_endpoint_to_paint_ms','value':3300,'event_id':'one', 'context':{'direction':'en->hi'}},
        {'metric':'caption_asr_ms','value':850,'event_id':'two', 'context':{'direction':'en->hi'}},
        {'metric':'webrtc_packet_loss_pct','value':7.5},
    ]}).status_code==200
    summary=c.post(f'/api/rooms/{room}/metrics/summary',json={'session_secret':session}).json()
    assert summary['metrics']['caption_endpoint_to_paint_ms']['p99']==3300
    assert summary['by_direction']['en->hi']['caption_asr_ms']['p95']==850
    assert len(summary['trends']['caption_endpoint_to_paint_ms'])==1
    assert any(x['metric']=='webrtc_packet_loss_pct' for x in summary['alerts'])
    assert c.post(f'/api/rooms/{room}/leave',json={'session_secret':session}).status_code==200
    result=c.post(f'/api/rooms/{room}/metrics/export-json',json={'session_secret':session})
    assert result.status_code==200
    payload=result.json()
    assert payload['schema']=='ps1.diagnostics.v2'
    assert len(payload['events'])==3
    assert c.post(f'/api/rooms/{room}/metrics/export-json',json={
        'session_secret':'not-valid-at-all-ssssssssssssssssssssssssssssssssss'}).status_code==403


def test_host_can_revoke_guest_and_prevent_rejoin(monkeypatch):
    from backend import app as controller
    async def fake_remove(room_id,identity):
        assert room_id and identity.startswith('g-')
    monkeypatch.setattr(controller,'remove_participant',fake_remove)
    c=TestClient(app)
    h=c.post('/api/rooms',json={'name':'Host','language':'en'}).json()
    room=h['room_id'];invite=h['invite_url'].split('#invite=')[1]
    g=c.post(f'/api/rooms/{room}/join',json={'name':'Guest','language':'hi','invite_secret':invite}).json()
    assert c.post(f'/api/rooms/{room}/remove-guest',json={'session_secret':g['session_secret']}).status_code==403
    result=c.post(f'/api/rooms/{room}/remove-guest',json={'session_secret':h['session_secret']})
    assert result.status_code==200 and result.json()['removed'] is True
    assert c.post(f'/api/rooms/{room}/refresh',json={'session_secret':g['session_secret']}).status_code==404


def test_bounded_segment_reason_and_adaptive_threshold():
    class VAD:
        def is_speech(self,data,rate):return any(data)
    seg=Segmenter(VAD(),max_segment_ms=400)
    items=[]
    for _ in range(50):items.extend(seg.push(b'\1'*FRAME_BYTES))
    assert len(items)>=2
    assert all(x['reason']=='max_duration' for x in items)
    assert all(x['audio_duration_ms']<=400 for x in items)
    seg.endpoint_ms=430
    assert seg.endpoint_ms==430


def test_scheduler_cancel_discards_pending():
    fair=FairInference(models=None)
    fair.offer('room:speaker',{'pcm':b'','source_lang':'en','target_lang':'hi'})
    assert 'room:speaker' in fair.pending
    fair.cancel_speaker('room:speaker')
    assert 'room:speaker' not in fair.pending
    assert fair.dropped==1


def test_official_analyzer_does_not_hide_missing_or_invalid():
    rows=[{'phrase_id':f'{i}','phrase_end_ms':1000, 'rendered_ms':1000+100*i} for i in range(100)]
    rows[33]['rendered_ms']=None
    data=summarize(rows)
    assert data['missing']==1
    assert data['rendered']==99
    assert data['caption_p95_pass_candidate'] is False
    rows[33]['rendered_ms']=500
    data=summarize(rows)
    assert data['invalid']==1 and not data['caption_p95_pass_candidate']


def test_provisional_then_final_keeps_segment_id_and_advances_revision():
    class VAD:
        def is_speech(self, data, rate): return any(data)
    segmenter=Segmenter(VAD(), enable_partials=True, partial_ms=400,
                        max_segment_ms=2000, endpoint_ms=290)
    output=[]
    for _ in range(30):output.extend(segmenter.push(bytes([1])*FRAME_BYTES))
    assert output and not output[0]['is_final']
    for _ in range(20):output.extend(segmenter.push(bytes(FRAME_BYTES)))
    assert output[-1]['is_final'] is True
    assert output[-1]['segment_id']==output[0]['segment_id']
    assert output[-1]['revision']>output[0]['revision']
