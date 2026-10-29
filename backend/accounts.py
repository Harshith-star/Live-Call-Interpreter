"""Fail-closed Better Auth session validation; no login bypass in production."""
import os
import httpx
from fastapi import HTTPException, Request
from . import store


async def lookup_account(cookie):
    if not cookie:
        raise HTTPException(401, 'login_required')
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(os.environ.get('INTERNAL_AUTH_URL', 'http://127.0.0.1:3001') +
                '/internal/session', headers={'Cookie':cookie,
                    'X-Worker-Key':os.environ.get('INTERNAL_WORKER_KEY','')})
            response.raise_for_status()
            data = response.json()
        if not data or not data.get('user', {}).get('id'):
            raise HTTPException(401, 'login_required')
        return data['user']['id']
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, 'login_service_unavailable')


async def require_account(request: Request):
    account = await lookup_account(request.headers.get('cookie', ''))
    # A room capability is additionally bound to the signed-in account.
    data = await request.json()
    session = data.get('session_secret') if isinstance(data, dict) else None
    if session:
        with store.connection() as c:
            binding = c.execute('SELECT account_id FROM seat_accounts WHERE session_hash=?',
                                (store.digest(session),)).fetchone()
        if not binding or binding['account_id'] != account:
            raise HTTPException(403, 'account_does_not_own_session')
    request.state.account_id = account
    return account


async def verify_room_proof(proof):
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.post(os.environ.get('INTERNAL_AUTH_URL', 'http://127.0.0.1:3001') +
                '/internal/bot-consume', headers={'X-Worker-Key':os.environ.get('INTERNAL_WORKER_KEY','')},
                json={'proof':proof})
            response.raise_for_status()
            if response.json().get('valid') is not True:
                raise HTTPException(403, 'security_check_required')
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, 'login_service_unavailable')


def bind_session(secret, account):
    with store.connection() as c:
        c.execute('INSERT OR IGNORE INTO seat_accounts VALUES (?,?)', (store.digest(secret),account))
