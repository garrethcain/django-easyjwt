import time

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from easyjwt_social import validation
from easyjwt_social.settings import api_settings

GOOGLE_ISSUER = "https://accounts.google.com"
GOOGLE_CLIENT_ID = "test-google-client-id.apps.googleusercontent.com"
GOOGLE_JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"


@pytest.fixture(scope="session")
def rsa_private_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def other_private_key():
    """A second key whose signatures must never validate (impersonation)."""
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeSigningKey:
    """Stands in for jwt.PyJWK (only the `.key` attribute is consumed)."""

    def __init__(self, key):
        self.key = key


@pytest.fixture
def mock_signing_key(monkeypatch, rsa_private_key):
    """Bypass JWKS fetching: serve the test RSA public key directly.

    PyJWKClient fetches over urllib, which `responses` cannot mock; the
    JWKS wiring itself is covered separately in test_validation.
    """
    fake = FakeSigningKey(rsa_private_key.public_key())
    monkeypatch.setattr(validation, "get_signing_key", lambda uri, token, timeout: fake)


@pytest.fixture
def social_enabled(monkeypatch):
    monkeypatch.setattr(api_settings, "SOCIAL_ENABLED", True)


@pytest.fixture
def social_urls(settings):
    settings.ROOT_URLCONF = "tests.test_social.urls"


def make_claims(sub="google-sub-123", email="social@example.com", **overrides):
    now = int(time.time())
    claims = {
        "iss": GOOGLE_ISSUER,
        "azp": GOOGLE_CLIENT_ID,
        "aud": GOOGLE_CLIENT_ID,
        "sub": sub,
        "email": email,
        "email_verified": True,
        "iat": now,
        "exp": now + 3600,
    }
    claims.update(overrides)
    return claims


def make_id_token(claims, key):
    return pyjwt.encode(claims, key, algorithm="RS256")
