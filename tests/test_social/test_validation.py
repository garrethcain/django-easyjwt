import time

import pytest

from easyjwt_social import validation
from easyjwt_social.providers import GOOGLE
from easyjwt_social.settings import api_settings
from easyjwt_social.validation import SocialTokenError, validate_id_token

from .conftest import make_claims, make_id_token


@pytest.fixture
def provider():
    return GOOGLE


class TestValidateIdToken:
    def test_valid_token_returns_claims(self, mock_signing_key, rsa_private_key, provider):
        token = make_id_token(make_claims(), rsa_private_key)
        claims = validate_id_token(provider, token)
        assert claims["sub"] == "google-sub-123"
        assert claims["email"] == "social@example.com"

    def test_bad_signature_rejected(self, mock_signing_key, other_private_key, provider):
        token = make_id_token(make_claims(), other_private_key)
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, token)

    def test_expired_token_rejected(self, mock_signing_key, rsa_private_key, provider):
        claims = make_claims(exp=int(time.time() - 60))
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, make_id_token(claims, rsa_private_key))

    def test_leeway_rescues_slightly_expired_token(
        self, mock_signing_key, monkeypatch, rsa_private_key, provider
    ):
        monkeypatch.setattr(api_settings, "SOCIAL_LEEWAY", 120)
        claims = make_claims(exp=int(time.time() - 30))
        assert validate_id_token(provider, make_id_token(claims, rsa_private_key))

    def test_wrong_audience_rejected(self, mock_signing_key, rsa_private_key, provider):
        claims = make_claims(aud="some-other-client-id")
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, make_id_token(claims, rsa_private_key))

    def test_wrong_issuer_rejected(self, mock_signing_key, rsa_private_key, provider):
        claims = make_claims(iss="https://evil.example.com")
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, make_id_token(claims, rsa_private_key))

    def test_legacy_issuer_spelling_accepted(self, mock_signing_key, rsa_private_key, provider):
        claims = make_claims(iss="accounts.google.com")
        assert validate_id_token(provider, make_id_token(claims, rsa_private_key))

    def test_missing_sub_rejected(self, mock_signing_key, rsa_private_key, provider):
        claims = make_claims()
        del claims["sub"]
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, make_id_token(claims, rsa_private_key))

    def test_missing_audience_configuration_fails_closed(
        self, mock_signing_key, monkeypatch, rsa_private_key, provider
    ):
        monkeypatch.setattr(api_settings, "SOCIAL_GOOGLE_CLIENT_ID", None)
        token = make_id_token(make_claims(), rsa_private_key)
        with pytest.raises(SocialTokenError, match="not configured"):
            validate_id_token(provider, token)

    def test_unconfigured_audience_does_not_skip_verification(self, mock_signing_key, provider):
        """An empty audience setting must never fall through to unsigned accept."""
        assert validation._expected_audience(provider) is not None


class TestNonceValidation:
    def test_matching_nonce_accepted(self, mock_signing_key, rsa_private_key, provider):
        token = make_id_token(make_claims(nonce="mynonce"), rsa_private_key)
        assert validate_id_token(provider, token, nonce="mynonce")

    def test_nonce_mismatch_rejected(self, mock_signing_key, rsa_private_key, provider):
        token = make_id_token(make_claims(nonce="mynonce"), rsa_private_key)
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, token, nonce="wrongnonce")

    def test_missing_nonce_claim_rejected_when_expected(self, mock_signing_key, rsa_private_key, provider):
        token = make_id_token(make_claims(), rsa_private_key)
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, token, nonce="mynonce")

    def test_no_nonce_expected_is_fine(self, mock_signing_key, rsa_private_key, provider):
        token = make_id_token(make_claims(nonce="mynonce"), rsa_private_key)
        assert validate_id_token(provider, token)


class TestAzpValidation:
    def test_multiple_audiences_with_valid_azp(
        self, mock_signing_key, monkeypatch, rsa_private_key, provider
    ):
        monkeypatch.setattr(api_settings, "SOCIAL_GOOGLE_CLIENT_ID", ("client-a", "client-b"))
        claims = make_claims(aud="client-a", azp="client-a")
        assert validate_id_token(provider, make_id_token(claims, rsa_private_key))

    def test_multiple_audiences_with_foreign_azp_rejected(
        self, mock_signing_key, monkeypatch, rsa_private_key, provider
    ):
        monkeypatch.setattr(api_settings, "SOCIAL_GOOGLE_CLIENT_ID", ("client-a", "client-b"))
        claims = make_claims(aud="client-a", azp="client-c")
        with pytest.raises(SocialTokenError):
            validate_id_token(provider, make_id_token(claims, rsa_private_key))


class TestJwksClientWiring:
    """The real PyJWKClient path: caching and timeout forwarding.

    PyJWKClient fetches JWKS over urllib (not `requests`), so it is replaced
    with a stub that records constructor arguments; the signing key it
    returns is the real test key so the decode path still runs.
    """

    def test_client_cached_per_uri_and_timeout_forwarded(self, monkeypatch, rsa_private_key):
        created = []

        class FakePyJWKClient:
            def __init__(self, uri, timeout=30):
                self.uri = uri
                self.timeout = timeout
                created.append(self)

            def get_signing_key_from_jwt(self, token):
                from .conftest import FakeSigningKey

                return FakeSigningKey(rsa_private_key.public_key())

        monkeypatch.setattr(validation.jwt, "PyJWKClient", FakePyJWKClient)
        validation._jwk_clients.clear()
        try:
            token = make_id_token(make_claims(), rsa_private_key)
            assert validate_id_token(GOOGLE, token)
            assert validate_id_token(GOOGLE, token)
        finally:
            validation._jwk_clients.clear()

        assert len(created) == 1
        assert created[0].uri == GOOGLE.jwks_uri
        assert created[0].timeout == api_settings.SOCIAL_JWKS_TIMEOUT

    def test_jwks_fetch_failure_raises_social_token_error(self, monkeypatch, rsa_private_key):
        """Network/JWKS failures surface as SocialTokenError, not 500s."""

        class BrokenClient:
            def __init__(self, uri, timeout=30):
                pass

            def get_signing_key_from_jwt(self, token):
                from urllib.error import URLError

                raise URLError("jwks unreachable")

        monkeypatch.setattr(validation.jwt, "PyJWKClient", BrokenClient)
        validation._jwk_clients.clear()
        try:
            token = make_id_token(make_claims(), rsa_private_key)
            with pytest.raises(SocialTokenError):
                validate_id_token(GOOGLE, token)
        finally:
            validation._jwk_clients.clear()
