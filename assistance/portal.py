"""Single-process, attended Bimmhacks support desk. No access to the installer or the car."""
import argparse
import asyncio
import json
import secrets
import time
from contextlib import suppress
from pathlib import Path

from aiohttp import web, WSMsgType
from webauthn import options_to_json

from device import Device, Rejected

WEB = Path(__file__).with_name('web')
WEB_ASSETS = ('/portal.css', '/portal.js', '/windows.css', '/windows.js')
WAIT, REVIEW, ACTIVE = 300, 90, 1200
MAX_VISITORS = 48
# Customers can also explicitly report readiness after approval, without sending any fields.
CHECKS = ('cable', 'detection', 'backup')
NOTES = {
    'cable': 'Please check that both ends of the cable are seated while the car is parked.',
    'backup': 'Please keep your original backup unchanged. Check that you can see it in the backup list.',
    'pause': 'Pause here. Please contact your technician before making any changes.',
    'done': 'Review complete. You can end the session now.',
}


class Desk:
    """One event loop owns all transitions. No await between a check and its state change."""
    def __init__(self):
        self.invites = {}
        self.customer = self.technician = None
        self.deadline = 0
        self.approved = False
        self.reported_ready = False

    def invite(self, visitor):
        if self.customer is not None:
            raise Rejected('The technician is busy. Please try again later.')
        code = str(100000000 + secrets.randbelow(900000000))
        while code in self.invites:
            code = str(100000000 + secrets.randbelow(900000000))
        self.invites[code] = visitor, time.monotonic() + WAIT
        return code

    def claim(self, technician, code):
        if self.customer is not None:
            raise Rejected('A request or session is already open.')
        entry = self.invites.pop(code, None)
        if not entry or time.monotonic() >= entry[1] or entry[0].closed:
            raise Rejected('This number is invalid or expired. Ask for a new number.')
        self.customer, self.technician = entry[0], technician
        self.deadline = time.monotonic() + REVIEW
        return self.customer

    def handle(self, peer, data):
        if time.monotonic() >= self.deadline or (peer is not self.customer and peer is not self.technician):
            raise Rejected('There is no current request.')
        if not self.approved and peer is self.customer and set(data) == {'action', *CHECKS} \
                and data['action'] == 'accept' and all(data[k] in ('yes', 'no', 'unknown') for k in CHECKS):
            self.approved = True
            self.deadline = time.monotonic() + ACTIVE
            return self.technician, dict(event='accepted', seconds=ACTIVE, checks={k: data[k] for k in CHECKS})
        if self.approved and peer is self.customer and data == {'action': 'ready'} and not self.reported_ready:
            self.reported_ready = True
            return self.technician, dict(event='ready')
        if self.approved and peer is self.technician and set(data) == {'action', 'note'} \
                and data['action'] == 'note' and isinstance(data['note'], str) and data['note'] in NOTES:
            return self.customer, dict(event='note', text=NOTES[data['note']])
        raise Rejected('This action is unavailable.')

    def remove(self, peer):
        for code, (waiting, _) in list(self.invites.items()):
            if waiting is peer:
                del self.invites[code]
        if peer is self.customer or peer is self.technician:
            other = self.customer if peer is self.technician else self.technician
            self.technician = self.customer = None
            self.approved = False
            self.reported_ready = False
            self.deadline = 0
            return other


async def receive(ws, seconds):
    msg = await ws.receive(timeout=seconds)
    if msg.type != WSMsgType.TEXT:
        raise ConnectionError
    try:
        data = msg.json()
    except (ValueError, RecursionError):
        raise Rejected('Invalid request.') from None
    if not isinstance(data, dict):
        raise Rejected('Invalid request.')
    return data


async def identify(device, ws, first):
    enroll = first.get('action') == 'enroll'
    if enroll and set(first) == {'action', 'token'} and first['token']:
        options = device.begin(first['token'])
    elif first.get('action') == 'request' and set(first) == {'action', 'code'} \
            and isinstance(first['code'], str) and len(first['code']) == 9 and first['code'].isdigit():
        options = device.begin()
    else:
        raise Rejected('Invalid request.')
    await ws.send_json(dict(event='challenge', options=json.loads(options_to_json(options))))
    # This challenge can only be answered once on this connection, for this request.
    reply = await receive(ws, 60)
    try:
        device.verify(options.challenge, reply.get('credential'), enroll)
    except Rejected:
        raise
    except Exception:
        # Never log a credential, customer code or raw WebAuthn exception.
        raise Rejected('Device verification failed. Use the enrolled laptop and try again.') from None
    return enroll


async def finish(ws, reason):
    if not ws.closed:
        with suppress(ConnectionError, asyncio.TimeoutError):
            await ws.send_json(dict(event='end', reason=reason))
            await ws.close()


def create_app(device):
    desk = Desk()
    visitors = set()

    @web.middleware
    async def secure(request, handler):
        if request.host != device.origin.split('://')[1] or request.query_string:
            raise web.HTTPForbidden()
        response = await handler(request)
        if not response.prepared:
            response.headers.update({
                'Cache-Control': 'no-store',
                'Content-Security-Policy': "default-src 'self'; connect-src 'self' " +
                    device.origin.replace('http', 'ws', 1) +
                    "; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'",
                'Referrer-Policy': 'no-referrer',
                'X-Content-Type-Options': 'nosniff',
                'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
            })
        return response

    app = web.Application(middlewares=[secure], client_max_size=16384)

    async def page(request):
        name = request.path[1:] if request.path in WEB_ASSETS else 'index.html'
        return web.FileResponse(WEB / name)

    async def connect(request):
        if request.headers.get('Origin') != device.origin:
            raise web.HTTPForbidden()
        if len(visitors) >= MAX_VISITORS:
            raise web.HTTPServiceUnavailable()
        ws = web.WebSocketResponse(heartbeat=15, timeout=2, compress=False, max_msg_size=16384)
        visitors.add(ws)
        reason = 'Session ended.'
        try:
            await ws.prepare(request)
            first = await receive(ws, 15)
            if first == {'action': 'invite'}:
                if not device.pin:
                    raise Rejected('This portal has not been set up yet.')
                await ws.send_json(dict(event='invite', code=desk.invite(ws), seconds=WAIT))
            elif await identify(device, ws, first):
                reason = 'Laptop enrolled. Open the technician portal to request a session.'
                return ws
            else:
                customer = desk.claim(ws, first['code'])
                await ws.send_json(dict(event='waiting', seconds=REVIEW))
                await customer.send_json(dict(event='review', seconds=REVIEW))
            while True:
                # The shared session deadline starts at consent, not at the technician's request.
                data = await receive(ws, WAIT + REVIEW + ACTIVE)
                if data == {'action': 'end'}:
                    break
                if data == {'action': 'deny'} and ws is desk.customer and not desk.approved:
                    reason = 'Request declined. No answers were shared.'
                    break
                other, event = desk.handle(ws, data)
                await other.send_json(event)
                if event['event'] == 'accepted':
                    await ws.send_json(dict(event='accepted', seconds=ACTIVE))
                elif event['event'] == 'ready':
                    await ws.send_json(dict(event='readySent'))
                elif event['event'] == 'note':
                    await ws.send_json(dict(event='sent'))
        except Rejected as error:
            reason = str(error)
        except (ConnectionError, asyncio.TimeoutError):
            reason = 'Connection closed or timed out.'
        finally:
            other = desk.remove(ws)
            visitors.discard(ws)
            if other is not None:
                await finish(other, reason)
            if ws.prepared:
                await finish(ws, reason)
        return ws

    async def expire():
        while True:
            await asyncio.sleep(1)
            now = time.monotonic()
            stale = [ws for ws, until in desk.invites.values() if until <= now]
            if desk.customer is not None and desk.deadline <= now:
                stale.append(desk.customer)
            closing = []
            for ws in stale:
                other = desk.remove(ws)
                closing.append(finish(ws, 'Time expired. Start again with a new number.'))
                if other is not None:
                    closing.append(finish(other, 'Time expired.'))
            await asyncio.gather(*closing)

    async def lifetime(app):
        task = asyncio.create_task(expire())
        yield
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def stop(app):
        await asyncio.gather(*(ws.close() for ws in list(visitors)))

    app.cleanup_ctx.append(lifetime)
    app.on_shutdown.append(stop)
    for url in ('/', '/windows', '/technician', '/enroll', *WEB_ASSETS):
        app.router.add_get(url, page)
    app.router.add_get('/session', connect)
    return app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', default='http://localhost:8765', help='Exact public HTTPS origin')
    parser.add_argument('--enroll', action='store_true', help='Allow first laptop enrollment for ten minutes')
    args = parser.parse_args()
    try:
        device = Device(args.origin, Path.home() / '.bimmhacks' / 'assistance-device.json', args.enroll)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if device.setup_token:
        print(f'On the technician laptop open {device.origin}/enroll\nPrivate setup code (10 minutes): '
              f'{device.setup_token}', flush=True)
    print('Support portal:', device.origin)
    web.run_app(create_app(device), host='127.0.0.1', port=8765, access_log=None, reuse_port=False)
