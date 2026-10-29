"""Bound JSON requests before parsing, including bodies without Content-Length."""
import os
from urllib.parse import urlsplit
from starlette.responses import JSONResponse


class RequestLimits:
    def __init__(self, app, max_bytes=65536):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = dict(scope['headers'])
        base = os.environ.get('PS1_PUBLIC_BASE_URL', '').rstrip('/')
        origin = headers.get(b'origin', b'').decode('latin1')
        if base and origin and origin != base:
            return await JSONResponse({'detail':'origin_not_allowed'}, 403)(scope, receive, send)
        host = headers.get(b'host', b'').decode('latin1').split(':')[0]
        allowed = {urlsplit(base).hostname, 'api', 'localhost', '127.0.0.1'}
        if base and host not in allowed:
            return await JSONResponse({'detail':'host_not_allowed'}, 400)(scope, receive, send)
        if scope['method'] not in {'POST', 'PUT', 'PATCH'}:
            return await self.app(scope, receive, send)
        media_type = headers.get(b'content-type', b'').split(b';')[0].strip().lower()
        if media_type != b'application/json':
            return await JSONResponse({'detail':'json_required'}, 415)(scope, receive, send)
        try:
            declared = int(headers.get(b'content-length', b'0'))
        except ValueError:
            declared = self.max_bytes + 1
        if declared < 0 or declared > self.max_bytes:
            return await JSONResponse({'detail':'request_too_large'}, 413)(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                return
            body.extend(message.get('body', b''))
            if len(body) > self.max_bytes:
                return await JSONResponse({'detail':'request_too_large'}, 413)(scope, receive, send)
            if not message.get('more_body'):
                break
        delivered = False
        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type':'http.request', 'body':bytes(body), 'more_body':False}
            return await receive()
        await self.app(scope, bounded_receive, send)
