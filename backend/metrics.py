"""Persisted, permission-scoped PS1 telemetry. No microphone audio or transcript text."""
import csv
import io
import json
import math
import sqlite3
import statistics
import time

from . import store

# Accepted numbers only: bounded to prevent surprise unbounded database writes.
METRICS = {
    'api_rtt_ms', 'clock_rtt_ms', 'clock_uncertainty_ms',
    'caption_endpoint_to_paint_ms', 'caption_speech_end_estimate_ms',
    'caption_transport_ms', 'caption_worker_queue_ms', 'caption_asr_ms',
    'caption_mt_ms', 'caption_processing_ms', 'caption_audio_segment_ms',
    'caption_endpoint_tail_ms', 'caption_dropped', 'caption_processing_error',
    'webrtc_jitter_ms', 'webrtc_packets_lost', 'webrtc_packet_loss_pct',
    'webrtc_playout_delay_ms', 'webrtc_rtt_ms',
    'reconnect_outage_ms', 'connection_state', 'caption_stale',
    'caption_reference_to_paint_ms',
}
MAX_BATCH = 60


def ensure(c):
    c.execute('''CREATE TABLE IF NOT EXISTS diagnostic_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        room_id TEXT NOT NULL,
        seat_identity TEXT NOT NULL,
        metric TEXT NOT NULL,
        value REAL NOT NULL,
        observed_at_ms INTEGER NOT NULL,
        recorded_at_ms INTEGER NOT NULL,
        event_id TEXT NOT NULL DEFAULT '',
        context TEXT NOT NULL DEFAULT '{}'
    )''')
    c.execute('CREATE INDEX IF NOT EXISTS diag_room_metric ON diagnostic_events(room_id, metric, id)')
    c.execute('CREATE INDEX IF NOT EXISTS diag_room_time ON diagnostic_events(room_id, recorded_at_ms)')
    c.execute('''CREATE UNIQUE INDEX IF NOT EXISTS diag_event_dedupe
       ON diagnostic_events(room_id, seat_identity, metric, event_id) WHERE event_id != '' ''')


def put(room_id, identity, samples):
    now = int(time.time() * 1000)
    if len(samples) > MAX_BATCH:
        raise ValueError('batch_too_large')
    with store.transaction() as c:
        ensure(c)
        for s in samples:
            metric = s['metric']
            value = float(s['value'])
            if metric not in METRICS or not math.isfinite(value) or abs(value) > 1e9:
                raise ValueError('invalid_metric')
            when = int(s.get('observed_at_ms') or now)
            if abs(when-now) > 86400000:
                when=now
            context = s.get('context') or {}
            if len(json.dumps(context, ensure_ascii=False)) > 1024:
                raise ValueError('context_too_large')
            event_id = str(s.get('event_id') or '')
            if len(event_id) > 100:
                raise ValueError('event_id_too_long')
            c.execute('''INSERT OR IGNORE INTO diagnostic_events
                (room_id, seat_identity, metric, value, observed_at_ms, recorded_at_ms, event_id, context)
                VALUES (?,?,?,?,?,?,?,?)''',
                (room_id, identity, metric, value, when, now, event_id, json.dumps(context, separators=(',',':'))))
        # Keep exports and storage bounded even for an authenticated spammer.
        c.execute('DELETE FROM diagnostic_events WHERE room_id=? AND id NOT IN '
                  '(SELECT id FROM diagnostic_events WHERE room_id=? ORDER BY id DESC LIMIT 20000)',
                  (room_id,room_id))
        c.execute('DELETE FROM diagnostic_events WHERE recorded_at_ms<?',(now-7*86400000,))


def percentile(values, p):
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered)-1) * p
    low = math.floor(index)
    high = math.ceil(index)
    return round(ordered[low] + (ordered[high]-ordered[low])*(index-low), 2)


def summarize(room_id):
    with store.connection() as c:
        ensure(c)
        result = c.execute("""SELECT metric, value, seat_identity, observed_at_ms, context
            FROM diagnostic_events WHERE room_id=? ORDER BY id DESC LIMIT 20000""", (room_id,)).fetchall()
    by, directions, trends = {}, {}, {}
    for row in result:
        key = row['metric']
        by.setdefault(key, []).append(row['value'])
        # Direction is only measured for caption samples with a valid speaker label.
        if key.startswith('caption_'):
            try: direction = json.loads(row['context']).get('direction')
            except (TypeError, ValueError): direction = None
            if direction in ('en->hi', 'hi->en'):
                directions.setdefault(direction, {}).setdefault(key, []).append(row['value'])
        if key in {'caption_endpoint_to_paint_ms','caption_speech_end_estimate_ms',
                   'caption_reference_to_paint_ms','webrtc_rtt_ms','webrtc_packet_loss_pct',
                   'caption_worker_queue_ms','caption_asr_ms','caption_mt_ms'}:
            trend = trends.setdefault(key, [])
            if len(trend)<60:
                trend.append({'at':row['observed_at_ms'], 'value':round(row['value'],2)})
    aggregated = {k:{'count':len(v),'p50':percentile(v,.5), 'p95':percentile(v,.95),
                   'p99':percentile(v,.99), 'max':round(max(v),2),
                   'latest':round(v[0],2), 'mean':round(statistics.fmean(v),2)}
                  for k,v in by.items()}
    alerts=[]
    thresholds=[('caption_speech_end_estimate_ms',3000,'Estimated caption delay is high'),
                ('caption_worker_queue_ms',700,'CPU inference queue is growing'),
                ('webrtc_rtt_ms',300,'Network RTT is elevated'),
                ('webrtc_packet_loss_pct',5,'Packet loss is high')]
    for metric, limit, message in thresholds:
        if aggregated.get(metric,{}).get('p95',0)>limit:
            alerts.append({'metric':metric, 'message':message,
                           'p95':aggregated[metric]['p95'], 'threshold':limit})
    if aggregated.get('caption_dropped',{}).get('count',0):
        alerts.append({'metric':'caption_dropped','message':'Worker dropped queued caption segments',
                       'count':aggregated['caption_dropped']['count']})
    return {'samples':len(result), 'metrics':aggregated,
       'by_direction':{d:{k:{'count':len(v),'p95':percentile(v,.95),'p50':percentile(v,.5)}
                  for k,v in metrics.items()} for d,metrics in directions.items()},
       'trends':{k:list(reversed(v)) for k,v in trends.items()}, 'alerts':alerts,
       'measurement_note':'Estimated caption delay is NOT original phrase-end-to-screen p95. '
                          'Only instrumented FLEURS browser benchmark produces reference timestamps.'}


def export_json(room_id):
    return json.dumps({'schema':'ps1.diagnostics.v2','room_id':room_id,
        'exported_at_ms':int(time.time()*1000),'summary':summarize(room_id),
        'events':records(room_id)},ensure_ascii=False,indent=2)


def records(room_id):
    with store.connection() as c:
        ensure(c)
        return [dict(x) for x in c.execute('''SELECT id, room_id, seat_identity, metric, value,
            observed_at_ms, recorded_at_ms, event_id, context FROM diagnostic_events
            WHERE room_id=? ORDER BY id''', (room_id,))]


def export_csv(room_id):
    output=io.StringIO()
    fields=['id','room_id','seat_identity','metric','value','observed_at_ms','recorded_at_ms','event_id','context']
    writer=csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    # Spreadsheet applications evaluate formula-looking text even inside CSV quotes.
    def safe(value):
        if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')):
            return "'" + value
        return value
    writer.writerows({key:safe(value) for key,value in row.items()} for row in records(room_id))
    return output.getvalue()
