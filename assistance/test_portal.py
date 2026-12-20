"""Offline permissions, lifecycle and device tests for Remote Assistance."""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer
from webauthn.helpers.structs import CredentialDeviceType

from portal import Desk, Device, Rejected, create_app

ORIGIN = 'https://support.example.org'
ANSWER = dict(action='accept', cable='yes', detection='no', backup='unknown')
CREDENTIAL = dict(authenticatorAttachment='platform')


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.desk = Desk()
        self.client = SimpleNamespace(closed=False)
        self.tech = object()
        self.code = self.desk.invite(self.client)

    def test_exclusive_from_request_through_disconnect(self):
        other = SimpleNamespace(closed=False)
        code = self.desk.invite(other)
        self.desk.claim(self.tech, self.code)
        with self.assertRaises(Rejected):
            self.desk.claim(object(), code)
        with self.assertRaises(Rejected):
            self.desk.handle(self.tech, ANSWER)
        with self.assertRaises(Rejected):
            self.desk.handle(other, ANSWER)
        with self.assertRaises(Rejected):
            self.desk.handle(self.tech, dict(action='note', note='backup'))
        receiver, result = self.desk.handle(self.client, ANSWER)
        self.assertIs(receiver, self.tech)
        self.assertEqual(result['checks'], dict(cable='yes', detection='no', backup='unknown'))
        with self.assertRaises(Rejected):
            self.desk.claim(object(), code)
        with self.assertRaises(Rejected):
            self.desk.handle(self.client, ANSWER)
        with self.assertRaises(Rejected):
            self.desk.invite(other)
        self.assertIs(self.desk.remove(self.tech), self.client)
        self.assertIs(self.desk.claim(object(), code), other)
        self.assertFalse(self.desk.approved)

    def test_code_is_consumed_even_when_declined(self):
        self.desk.claim(self.tech, self.code)
        self.assertIs(self.desk.remove(self.client), self.tech)
        with self.assertRaises(Rejected):
            self.desk.claim(object(), self.code)

    def test_readiness_is_customer_only_once_per_approved_session(self):
        self.desk.claim(self.tech, self.code)
        ready = {'action': 'ready'}
        with self.assertRaises(Rejected):
            self.desk.handle(self.client, ready)
        self.desk.handle(self.client, ANSWER)
        for peer, data in [(self.tech, ready), (object(), ready), (self.client, dict(ready, message='text'))]:
            with self.assertRaises(Rejected):
                self.desk.handle(peer, data)
        self.assertEqual(self.desk.handle(self.client, ready), (self.tech, {'event': 'ready'}))
        with self.assertRaises(Rejected):
            self.desk.handle(self.client, ready)
        self.desk.remove(self.client)
        self.desk.claim(self.tech, self.desk.invite(self.client))
        self.desk.handle(self.client, ANSWER)
        self.assertEqual(self.desk.handle(self.client, ready), (self.tech, {'event': 'ready'}))

    def test_invite_timeout_and_request_timeout_are_enforced_on_use(self):
        with patch('portal.time.monotonic', return_value=time.monotonic() + 301):
            with self.assertRaises(Rejected):
                self.desk.claim(self.tech, self.code)
        self.desk.claim(self.tech, self.desk.invite(self.client))
        self.desk.deadline = 0
        with self.assertRaises(Rejected):
            self.desk.handle(self.client, ANSWER)

    def test_only_published_choices_can_cross(self):
        self.desk.claim(self.tech, self.code)
        for event in (dict(ANSWER, extra='field'), dict(ANSWER, cable='arbitrary'),
                      dict(ANSWER, detection={}), dict(action='accept')):
            with self.assertRaises(Rejected):
                self.desk.handle(self.client, event)
        self.desk.handle(self.client, ANSWER)
        for note in ('test', {}, 'other', None, []):
            with self.assertRaises(Rejected):
                self.desk.handle(self.tech, dict(action='note', note=note))
        with self.assertRaises(Rejected):
            self.desk.handle(self.client, dict(action='note', note='backup'))
        self.desk.deadline = 0
        with self.assertRaises(Rejected):
            self.desk.handle(self.tech, dict(action='note', note='backup'))


class IdentityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'pin.json'
        self.device = Device(ORIGIN, self.path, enroll=True)
        self.record = SimpleNamespace(credential_id=b'id', credential_public_key=b'key',
                                      sign_count=1, credential_device_type=CredentialDeviceType.SINGLE_DEVICE,
                                      credential_backed_up=False, new_sign_count=2)

    def test_setup_requires_local_code_and_expires(self):
        with self.assertRaises(Rejected):
            self.device.begin('wrong')
        with self.assertRaises(ValueError):
            Device(ORIGIN, self.path)
        self.device.setup_deadline = 0
        with self.assertRaises(Rejected):
            self.device.begin(self.device.setup_token)

    def test_only_one_credential_persists(self):
        token = self.device.setup_token
        challenge = self.device.begin(token).challenge
        with patch('device.verify_registration_response', return_value=self.record) as verify:
            self.device.verify(challenge, CREDENTIAL, True)
            self.assertTrue(verify.call_args.kwargs['require_user_verification'])
            with self.assertRaises(Rejected):
                self.device.verify(challenge, CREDENTIAL, True)
        self.assertNotIn(token, self.path.read_text())
        with self.assertRaises(ValueError):
            Device(ORIGIN, self.path, enroll=True)
        with self.assertRaises(ValueError):
            Device('https://other.example.org', self.path)
        device = Device(ORIGIN, self.path)
        with patch('device.verify_authentication_response', return_value=self.record) as verify:
            device.verify(device.begin().challenge, CREDENTIAL, False)
            self.assertEqual(json.loads(self.path.read_text())['counter'], 2)
            self.assertTrue(verify.call_args.kwargs['require_user_verification'])
            self.record.credential_id = b'other'
            with self.assertRaises(Rejected):
                device.verify(device.begin().challenge, CREDENTIAL, False)
            self.record.credential_id = b'id'
            self.record.credential_backed_up = True
            with self.assertRaises(Rejected):
                device.verify(device.begin().challenge, CREDENTIAL, False)

    def test_no_synced_or_external_authenticator(self):
        challenge = self.device.begin(self.device.setup_token).challenge
        with self.assertRaises(Rejected):
            self.device.verify(challenge, {'authenticatorAttachment': 'cross-platform'}, True)
        self.record.credential_device_type = CredentialDeviceType.MULTI_DEVICE
        with patch('device.verify_registration_response', return_value=self.record):
            with self.assertRaises(Rejected):
                self.device.verify(challenge, CREDENTIAL, True)
        self.assertFalse(self.path.exists())


class PortalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.device = SimpleNamespace(origin=ORIGIN, pin=True)
        self.client = TestClient(TestServer(create_app(self.device)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.headers = {'Host': 'support.example.org', 'Origin': ORIGIN}

    async def connect(self, first):
        ws = await self.client.ws_connect('/session', headers=self.headers)
        await ws.send_json(first)
        return ws

    async def test_browser_origin_and_security_headers(self):
        for headers in ({'Host': 'support.example.org'}, dict(self.headers, Origin='https://another.example'),
                        dict(self.headers, Host='another.example')):
            self.assertEqual((await self.client.get('/session', headers=headers)).status, 403)
        for route in ('/', '/technician', '/enroll', '/windows', '/windows.css', '/windows.js'):
            response = await self.client.get(route, headers=self.headers)
            self.assertEqual(response.status, 200)
            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual((await self.client.get('/?token=abc', headers=self.headers)).status, 403)

    async def test_disconnect_and_approval_expiry(self):
        with patch('portal.identify', return_value=False), patch('portal.REVIEW', 0.1):
            customer = await self.connect(dict(action='invite'))
            code = (await customer.receive_json())['code']
            tech = await self.connect(dict(action='request', code=code))
            self.assertEqual((await tech.receive_json())['event'], 'waiting')
            self.assertEqual((await customer.receive_json())['event'], 'review')
            self.assertEqual((await customer.receive_json(timeout=3))['event'], 'end')
            await customer.close()
            self.assertEqual((await tech.receive_json(timeout=3))['event'], 'end')
            await tech.close()

    async def test_second_request_cannot_take_over_or_read_another_session(self):
        with patch('portal.identify', return_value=False):
            first = await self.connect(dict(action='invite'))
            second = await self.connect(dict(action='invite'))
            code = (await first.receive_json())['code']
            other = (await second.receive_json())['code']
            tech = await self.connect(dict(action='request', code=code))
            self.assertEqual((await tech.receive_json())['event'], 'waiting')
            self.assertEqual((await first.receive_json())['event'], 'review')
            for stage in ('review', 'active'):
                if stage == 'active':
                    await first.send_json(ANSWER)
                    self.assertEqual((await first.receive_json())['event'], 'accepted')
                    self.assertEqual((await tech.receive_json())['checks']['backup'], 'unknown')
                attempt = await self.connect(dict(action='request', code=other))
                self.assertEqual((await attempt.receive_json())['event'], 'end')
                await attempt.close()
            await tech.close()
            self.assertEqual((await first.receive_json(timeout=3))['event'], 'end')
            await first.close()
            await second.close()


@unittest.skipUnless((Path(__file__).resolve().parents[1] / 'installer/bimmhacks_installer.py').is_file(),
                     'The desktop launcher is separate from the standalone portal')
class LauncherTests(unittest.TestCase):
    def test_windows_setup_opens_local_or_hosted_guide(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'installer'))
        self.addCleanup(sys.path.pop, 0)
        from bimmhacks_installer import assistance_url
        from make_client_package import PC_TOP_FILES, POCKET_TOP_FILES
        local = Path(__file__).resolve().parent / 'web/index.html'
        self.assertEqual(assistance_url('', '/windows'), local.as_uri())
        self.assertEqual(assistance_url(ORIGIN, '/windows'), ORIGIN + '/windows')
        self.assertEqual(assistance_url(ORIGIN + '/windows/', '/windows'), ORIGIN + '/windows')
        self.assertEqual(assistance_url(ORIGIN + '/windows', '/technician'), ORIGIN + '/technician')
        with self.assertRaises(ValueError):
            assistance_url('http://example.org/windows', '/windows')
        with self.assertRaises(ValueError):
            assistance_url('', '/')
        for name in ('index.html', 'portal.css', 'portal.js', 'windows.css', 'windows.js'):
            self.assertIn('assistance/web/' + name, PC_TOP_FILES)
            self.assertNotIn('assistance/web/' + name, POCKET_TOP_FILES)

    def test_bare_portal_address_only(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'installer'))
        self.addCleanup(sys.path.pop, 0)
        from bimmhacks_installer import assistance_origin
        self.assertEqual(assistance_origin(ORIGIN + '/'), ORIGIN)
        self.assertEqual(assistance_origin('http://localhost:8765'), 'http://localhost:8765')
        for bad in ('', 'http://example.org', 'https://user@example.org', 'https://example.org/folder',
                    'https://example.org?q=test', 'file:///x', 'javascript:alert(1)'):
            with self.assertRaises(ValueError):
                assistance_origin(bad)


if __name__ == '__main__':
    unittest.main()
