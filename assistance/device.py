"""The portal trusts a single, non-syncing WebAuthn platform credential."""
import json
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from webauthn import (
    generate_authentication_options, generate_registration_options,
    verify_authentication_response, verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorAttachment, AuthenticatorSelectionCriteria, AuthenticatorTransport,
    CredentialDeviceType, PublicKeyCredentialDescriptor, UserVerificationRequirement,
)


class Rejected(ValueError):
    """A user-facing error with no credential or session data."""


class Device:
    def __init__(self, origin, path, enroll=False):
        parsed = urlsplit(origin)
        if not parsed.hostname or parsed.username is not None or parsed.netloc != parsed.netloc.lower() \
                or origin != f'{parsed.scheme}://{parsed.netloc}' or (
                    parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname == 'localhost')):
            raise ValueError('Use an HTTPS origin without a path, or http://localhost for local tests.')
        self.origin = origin
        self.rp = parsed.hostname
        self.path = Path(path)
        self.setup_token = None
        if self.path.exists():
            self.pin = json.loads(self.path.read_text(encoding='utf-8'))
            if self.pin['origin'] != origin:
                raise ValueError('The enrolled device belongs to a different portal origin.')
            if enroll:
                raise ValueError('A technician is already enrolled.')
        elif enroll:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.pin = None
            self.setup_token = secrets.token_urlsafe(24)
            self.setup_deadline = time.monotonic() + 600
        else:
            raise ValueError('No technician enrolled. Start once with --enroll.')

    def begin(self, setup_token=None):
        if setup_token is not None:
            if not self.setup_token or time.monotonic() >= self.setup_deadline or not isinstance(setup_token, str) \
                    or not secrets.compare_digest(self.setup_token.encode(), setup_token.encode()):
                raise Rejected('Enrollment is unavailable or the setup code has expired.')
            return generate_registration_options(
                rp_id=self.rp, rp_name='Bimmhacks Assistance', user_name='Technician',
                authenticator_selection=AuthenticatorSelectionCriteria(
                    authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                    user_verification=UserVerificationRequirement.REQUIRED))
        if not self.pin:
            raise Rejected('The technician has not finished setup.')
        return generate_authentication_options(
            rp_id=self.rp, user_verification=UserVerificationRequirement.REQUIRED,
            allow_credentials=[PublicKeyCredentialDescriptor(
                id=bytes.fromhex(self.pin['id']), transports=[AuthenticatorTransport.INTERNAL])])

    def verify(self, challenge, credential, enrolling):
        if not isinstance(credential, dict) or credential.get('authenticatorAttachment') != 'platform':
            raise Rejected('Use the built-in authenticator on the technician laptop.')
        args = dict(credential=credential, expected_challenge=challenge, expected_rp_id=self.rp,
                    expected_origin=self.origin, require_user_verification=True)
        if enrolling:
            if self.pin or not self.setup_token or time.monotonic() >= self.setup_deadline:
                raise Rejected('Enrollment is closed.')
            result = verify_registration_response(**args)
        else:
            result = verify_authentication_response(
                **args, credential_public_key=bytes.fromhex(self.pin['key']),
                credential_current_sign_count=self.pin['counter'])
            if result.credential_id.hex() != self.pin['id']:
                raise Rejected('This device is not enrolled.')
        if result.credential_device_type != CredentialDeviceType.SINGLE_DEVICE or result.credential_backed_up:
            raise Rejected('This passkey can sync. Use a device-bound credential on this laptop.')
        if enrolling:
            pin = dict(origin=self.origin, id=result.credential_id.hex(),
                       key=result.credential_public_key.hex(), counter=result.sign_count)
            with self.path.open('x', encoding='utf-8') as f:
                json.dump(pin, f)
            self.pin = pin
            self.setup_token = None
        elif result.new_sign_count != self.pin['counter']:
            updated = dict(self.pin, counter=result.new_sign_count)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(updated), encoding='utf-8')
            tmp.replace(self.path)
            self.pin = updated
