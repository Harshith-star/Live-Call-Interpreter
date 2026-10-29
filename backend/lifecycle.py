"""Reconcile private room lifetime with authoritative LiveKit presence."""
import asyncio
import logging
import os
import time

import httpx
from . import store
from .security import issue_room_admin_token, issue_participant_admin_token

LOG = logging.getLogger('ps1.lifecycle')


async def rpc(http, method, room_id, **values):
    token = (issue_room_admin_token(room_id) if method == 'DeleteRoom'
             else issue_participant_admin_token(room_id))
    response = await http.post(os.environ.get('INTERNAL_LIVEKIT_HTTP', 'http://127.0.0.1:7880') +
        '/twirp/livekit.RoomService/' + method,
        headers={'Authorization':'Bearer ' + token}, json={'room':room_id, **values})
    if response.status_code == 404:
        return {'participants':[]}
    response.raise_for_status()
    return response.json()


async def delete_media_room(room_id):
    async with httpx.AsyncClient(timeout=2.5) as http:
        await rpc(http, 'DeleteRoom', room_id)


async def reconcile_rooms():
    with store.connection() as c:
        # Recheck recently closed rooms as well: self-hosted SFU JWTs can be replayed.
        rooms = [r['id'] for r in c.execute(
            'SELECT id FROM rooms WHERE closed=0 OR expires_at>?', (time.time()-600,))]
    async with httpx.AsyncClient(timeout=2.5) as http:
        for room_id in rooms:
            try:
                observed_at = time.time()
                snapshot = await rpc(http, 'ListParticipants', room_id)
                with store.connection() as c:
                    allowed = {r['identity'] for r in c.execute(
                        'SELECT identity FROM seats WHERE room_id=? AND revoked=0', (room_id,))}
                people = [p['identity'] for p in snapshot.get('participants', [])
                          if not p['identity'].startswith('agent-')]
                for identity in set(people) - allowed:
                    await rpc(http, 'RemoveParticipant', room_id, identity=identity)
                if store.room_presence(room_id, bool(set(people) & allowed), observed_at):
                    await rpc(http, 'DeleteRoom', room_id)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                # A failed presence request is never evidence that a room is empty.
                LOG.warning('Room reconciliation deferred: %s', type(exc).__name__)


async def monitor_rooms():
    while True:
        try:
            await reconcile_rooms()
        except Exception as exc:
            LOG.warning('Room monitor retry: %s', type(exc).__name__)
        await asyncio.sleep(5)
