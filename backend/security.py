"""Small, auditable LiveKit JWT issuer. Secrets never leave the API process."""
import hashlib
import hmac
import os
import secrets
import time
import jwt


def random_secret(nbytes=32):
    return secrets.token_urlsafe(nbytes)


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def equal_hash(value: str, stored_hash: str) -> bool:
    return hmac.compare_digest(digest(value), stored_hash)


def issue_livekit_token(room: str, identity: str, name: str, *, worker=False) -> str:
    now = int(time.time())
    key = os.environ.get('LIVEKIT_API_KEY', '')
    secret = os.environ.get('LIVEKIT_API_SECRET', '')
    if len(key) < 3 or len(secret) < 16:
        raise RuntimeError('LIVEKIT_API_KEY / LIVEKIT_API_SECRET must be configured')
    return jwt.encode({
        'iss': key, 'sub': identity, 'nbf': now - 3, 'iat': now,
        'exp': now + (120 if worker else 60),
        'name': name, 'metadata': '',
        'video': {
            'room': room, 'roomJoin': True,
            'canSubscribe': True, 'canPublish': not worker,
            'canPublishSources': ['microphone'] if not worker else [],
            'canPublishData': bool(worker),
            # The browser validates the SFU-authenticated sender identity. Keep
            # the worker in the SDK roster; the UI filters agent-* from people.
            'hidden': False,
        }
    }, secret, algorithm='HS256')


def issue_room_admin_token(room: str) -> str:
    """Server-to-server Twirp DeleteRoom only; never handed to browsers."""
    now = int(time.time())
    return jwt.encode({'iss': os.environ['LIVEKIT_API_KEY'],
                       'nbf': now-3, 'exp': now+30,
                       'video': {'roomCreate': True}},
                      os.environ['LIVEKIT_API_SECRET'], algorithm='HS256')


def issue_participant_admin_token(room: str) -> str:
    """Only used server-side for RemoveParticipant. Never returned to clients."""
    now=int(time.time())
    return jwt.encode({'iss': os.environ['LIVEKIT_API_KEY'], 'nbf':now-3,
                       'exp':now+30, 'video':{'roomAdmin':True, 'room':room}},
                      os.environ['LIVEKIT_API_SECRET'], algorithm='HS256')
