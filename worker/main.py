"""Room subscriber: observes original WebRTC/Opus tracks, emits addressed captions."""
import asyncio
import json
import logging
import os
import time
import uuid

import httpx
from livekit import rtc

from backend.security import issue_livekit_token
from .inference import OfflineModels, FairInference
from .segmentation import Segmenter
from .speech_detection import RecentSpeechVad
from .streaming import StreamingSegmenter, StreamingInference

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
logging.getLogger('argostranslate').setLevel(logging.WARNING)
LOG = logging.getLogger('ps1.worker')

API_BASE = os.environ.get('INTERNAL_API_URL', 'http://127.0.0.1:8000')
LK_URL = os.environ.get('INTERNAL_LIVEKIT_URL', 'ws://127.0.0.1:7880')
WORKER_KEY = os.environ.get('INTERNAL_WORKER_KEY', '')


class RoomAgent:
    def __init__(self, room_id, fair):
        self.room_id = room_id
        self.fair = fair
        self.room = rtc.Room()
        self.audio_tasks = {}
        self.pending_tracks = {}  # Tracks can arrive before the next 2s seat poll.
        self.seats = {}
        self.healthy = fair.models.ready
        self.seq = {}
        self.session_id = uuid.uuid4().hex
        self.closed = False
        self.report_tasks = set()
        self.track_owners = {}

    async def start(self):
        self.room.on('track_subscribed')(self.on_track)
        self.room.on('track_unsubscribed')(self.off_track)
        self.room.on('participant_connected')(lambda participant: asyncio.create_task(self.send_status(participant.identity)))
        token = issue_livekit_token(self.room_id, 'agent-' + uuid.uuid4().hex, 'Caption engine', worker=True)
        await self.room.connect(LK_URL, token, options=rtc.RoomOptions(auto_subscribe=True))
        LOG.info('Agent subscribed to room %s', self.room_id[:8])
        for person in self.seats:
            await self.send_status(person)

    async def send_status(self, identity):
        if identity not in self.seats or self.closed:
            return
        msg = {'schema': 'ps1.status.v1', 'room_id': self.room_id,
               'status': 'ready' if self.healthy else 'translation_unavailable'}
        try:
            await self.room.local_participant.publish_data(
                json.dumps(msg).encode(), topic='ps1.status.v1',
                destination_identities=[identity], reliable=True)
        except Exception:
            pass

    def update_seats(self, seats):
        old = set(self.seats)
        self.seats = {s['identity']: s for s in seats if not s['revoked']}
        # LiveKit may subscribe to a guest's track before the API's next seat poll.
        # Activate deferred tracks when the corresponding seat is confirmed.
        for track_sid, (track, identity) in list(self.pending_tracks.items()):
            if identity in self.seats:
                del self.pending_tracks[track_sid]
                self.activate_track(track_sid, track, identity)
        for identity in old - set(self.seats):
            self.fair.cancel_speaker(self.room_id + ':' + identity)
            for sid, owner in list(self.track_owners.items()):
                if owner == identity:
                    task = self.audio_tasks.pop(sid, None)
                    if task: task.cancel()
                    self.track_owners.pop(sid, None)
        for identity in (set(self.seats) - old):
            if self.room.isconnected():
                asyncio.create_task(self.send_status(identity))

    def activate_track(self, track_sid, track, identity):
        if track_sid in self.audio_tasks or self.closed:
            return
        self.audio_tasks[track_sid] = asyncio.create_task(self.listen(track, identity))
        self.track_owners[track_sid] = identity

    def on_track(self, track, publication, participant):
        if track.kind != rtc.TrackKind.KIND_AUDIO or participant.identity.startswith('agent-'):
            return
        if participant.identity not in self.seats:
            self.pending_tracks[publication.sid] = (track, participant.identity)
            return
        self.activate_track(publication.sid, track, participant.identity)

    def off_track(self, track, publication, participant):
        self.pending_tracks.pop(publication.sid, None)
        self.track_owners.pop(publication.sid, None)
        task = self.audio_tasks.pop(publication.sid, None)
        if task:
            task.cancel()

    async def listen(self, track, speaker):
        vad = RecentSpeechVad()
        segmenter = (StreamingSegmenter(vad) if os.environ.get('STREAMING_TRANSLATION','0')=='1'
            else Segmenter(vad, enable_partials=os.environ.get('ENABLE_PARTIAL_CAPTIONS','0')=='1'))
        if os.environ.get('ASR_ENGINE','whisper')=='vosk':
            from .incremental import IncrementalSpeech
            segmenter=IncrementalSpeech(self.fair.models.speech[self.seats[speaker]['language']],vad)
        stream = rtc.AudioStream(track, sample_rate=16000, num_channels=1,
                                 frame_size_ms=20, capacity=20)
        try:
            async for event in stream:
                if self.closed:
                    break
                # Keep normal within-sentence pauses intact regardless of load.
                # Neural detection runs off the event loop so audio/signaling for
                # the other call is not blocked by this speaker's VAD.
                segments = await asyncio.to_thread(segmenter.push, event.frame.data.tobytes())
                for segment in segments:
                    self.enqueue(speaker, segment)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            LOG.warning('Audio stream interruption: %s', type(e).__name__)
        finally:
            await stream.aclose()

    def enqueue(self, speaker, segment):
        own = self.seats.get(speaker)
        if not own:
            return
        listeners = [s for sid, s in self.seats.items() if sid != speaker and not s['revoked']]
        if not listeners:
            return
        listener = listeners[0]
        language = own['language']
        target = listener['language']
        self.seq[speaker] = self.seq.get(speaker, 0) + 1
        sequence = self.seq[speaker]
        event_id = uuid.uuid4().hex
        # Closure pins all routing info at capture time; no cross-room publish.
        async def publish(source_text, translated, error, timing):
            packet = {
                'schema': 'ps1.caption.v1', 'room_id': self.room_id,
                'speaker_id': speaker, 'speaker_name': own['name'],
                'listener_id': listener['identity'],
                'segment_id': segment['segment_id'], 'event_id': event_id,
                'seq': sequence, 'revision': segment.get('revision',1),
                'is_final': segment.get('is_final',True), 'session_id': self.session_id,
                'source_lang': language, 'target_lang': target,
                'text': translated, 'source_text': source_text, 'status': error or 'ok',
                'captured_at_ms': segment['endpoint_wall_ms'],
                'emitted_at_ms': int(time.time() * 1000),
                'queue_ms': timing.get('queue_ms',0),
                'asr_ms': timing.get('asr_ms',0),
                'mt_ms': timing.get('mt_ms',0),
                'audio_segment_ms': segment['audio_duration_ms'],
                'endpoint_tail_ms': segment.get('trailing_silence_ms',0),
            }
            if not self.closed and listener['identity'] in self.seats and speaker in self.seats:
                try:
                    await self.room.local_participant.publish_data(
                        json.dumps(packet, ensure_ascii=False).encode(), reliable=True,
                        topic='ps1.caption.v1',
                        destination_identities=[listener['identity']])
                except Exception as exc:
                    LOG.debug('Caption not delivered: %s', type(exc).__name__)
            samples = [
                {'metric':'caption_worker_queue_ms','value':timing.get('queue_ms',0),'event_id':event_id, 'context':{'direction':f'{language}->{target}'}},
                {'metric':'caption_asr_ms','value':timing.get('asr_ms',0),'event_id':event_id, 'context':{'direction':f'{language}->{target}'}},
                {'metric':'caption_mt_ms','value':timing.get('mt_ms',0),'event_id':event_id, 'context':{'direction':f'{language}->{target}'}},
                {'metric':'caption_audio_segment_ms','value':segment['audio_duration_ms'],'event_id':event_id,
                 'context':{'reason':segment['reason'],'direction':f'{language}->{target}'}},
                {'metric':'caption_endpoint_tail_ms','value':segment.get('trailing_silence_ms',0),'event_id':event_id},
            ]
            if error: samples.append({'metric':'caption_processing_error','value':1,'event_id':event_id,'context':{'status':error}})
            task = asyncio.create_task(self.report(samples))
            self.report_tasks.add(task)
            task.add_done_callback(self.report_tasks.discard)
        def report_drop():
            task=asyncio.create_task(self.report([{'metric':'caption_dropped','value':1,
                'event_id':event_id,'context':{'reason':'newer_speech_replaced_pending_segment'}}]))
            self.report_tasks.add(task)
            task.add_done_callback(self.report_tasks.discard)
        self.fair.offer(self.room_id + ':' + speaker, {
            **({'source_text':segment['source_text'],'asr_ms':segment.get('asr_ms',0)} if 'source_text' in segment else {}),
            'segment_id':segment['segment_id'], 'is_final':segment.get('is_final',True),
            'pcm': segment['pcm'], 'source_lang': language,
            'target_lang': target, 'publish': publish, 'on_drop':report_drop,
            'valid':lambda: not self.closed and speaker in self.seats and listener['identity'] in self.seats,
        })

    async def report(self, samples):
        try:
            async with httpx.AsyncClient(timeout=2) as http:
                await http.post(API_BASE+'/internal/metrics',
                    headers={'X-Worker-Key':WORKER_KEY},
                    json={'room_id':self.room_id,'samples':samples})
        except Exception as exc:
            LOG.debug('Metric persist unavailable %s',type(exc).__name__)

    async def stop(self):
        self.closed = True
        for task in self.audio_tasks.values():
            task.cancel()
        if self.audio_tasks:
            await asyncio.gather(*self.audio_tasks.values(), return_exceptions=True)
        self.audio_tasks.clear()
        self.pending_tracks.clear()
        self.track_owners.clear()
        for identity in self.seats:
            self.fair.cancel_speaker(self.room_id + ':' + identity)
        if self.report_tasks:
            await asyncio.gather(*list(self.report_tasks),return_exceptions=True)
        await self.room.disconnect()


async def serve():
    if len(WORKER_KEY) < 24:
        raise RuntimeError('INTERNAL_WORKER_KEY missing')
    factory=OfflineModels
    if os.environ.get('ASR_ENGINE','whisper')=='vosk':
        from .incremental import IncrementalModels
        factory=IncrementalModels
    models = await asyncio.to_thread(factory)
    LOG.info('Translation engine=%s, ASR ready=%s', models.engine, models.ready)
    fair = (StreamingInference(models) if os.environ.get('STREAMING_TRANSLATION','0')=='1' and os.environ.get('ASR_ENGINE','whisper')!='vosk'
            else FairInference(models))
    processor = asyncio.create_task(fair.run())
    agents = {}
    async with httpx.AsyncClient(timeout=5) as http:
        try:
            while True:
                try:
                    await http.post(API_BASE + '/internal/heartbeat',
                                    headers={'X-Worker-Key': WORKER_KEY},
                                    json={'ready': models.ready})
                    response = await http.get(API_BASE + '/internal/rooms', headers={'X-Worker-Key': WORKER_KEY})
                    response.raise_for_status()
                    desired = {r['room_id']: r['seats'] for r in response.json()['rooms']}
                    for room_id in list(agents):
                        if room_id not in desired:
                            await agents.pop(room_id).stop()
                    for room_id, seats in desired.items():
                        if room_id in agents and not agents[room_id].room.isconnected():
                            LOG.warning('Agent lost room connection; rebuilding room subscription')
                            await agents.pop(room_id).stop()
                        if room_id not in agents:
                            agent = RoomAgent(room_id, fair)
                            agent.update_seats(seats)
                            try:
                                await agent.start()
                                agents[room_id] = agent
                            except Exception as exc:
                                LOG.warning('Room connection retry needed: %s', type(exc).__name__)
                                await agent.stop()
                        else:
                            agents[room_id].update_seats(seats)
                except Exception as e:
                    LOG.warning('Agent poll failed: %s', type(e).__name__)
                await asyncio.sleep(2)
        finally:
            fair.running = False
            fair.trigger.set()
            await asyncio.gather(*(agent.stop() for agent in agents.values()), return_exceptions=True)
            await processor


if __name__ == '__main__':
    asyncio.run(serve())
