"""Access metadata only: never log request bodies, tokens or database parameters."""
import logging
from time import perf_counter
from uuid import uuid4

from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger('app.requests')


class RequestLogMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        request_id = uuid4().hex
        scope.setdefault('state', {})['request_id'] = request_id
        started = perf_counter()
        status = 500

        async def send_response(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
                message.setdefault('headers', []).append((b'x-request-id', request_id.encode('ascii')))
            await send(message)

        try:
            await self.app(scope, receive, send_response)
        finally:
            route = scope.get('route')
            path = getattr(route, 'path', '<unmatched>')
            logger.info('%s %s status=%s duration_ms=%.2f request_id=%s',
                scope['method'], path, status, (perf_counter()-started)*1000, request_id)
