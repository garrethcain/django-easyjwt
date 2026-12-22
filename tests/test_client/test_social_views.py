import json

import pytest
import requests
import responses as responses_mock
from rest_framework.test import APIClient

from easyjwt_client.settings import api_settings
from easyjwt_user.models import User

REMOTE_SOCIAL = "http://remote-auth.test/auth/token/social/"
REMOTE_USER = "http://remote-auth.test/auth/user/"


@pytest.fixture
def client_urls(settings):
    settings.ROOT_URLCONF = "tests.test_client.urls"


@pytest.fixture
def social_enabled(monkeypatch):
    monkeypatch.setattr(api_settings, "SOCIAL_ENABLED", True)


@pytest.fixture
def cookie_mode(monkeypatch):
    monkeypatch.setattr(api_settings, "REFRESH_TOKEN_IN_COOKIE", True)


def _mock_remote(rsps, method, url, json_body, status=200):
    rsps.add(method, url, json=json_body, status=status)


def _get_csrf_token(client):
    client.get("/auth/csrf/")
    return client.cookies["csrftoken"].value


SOCIAL_PAYLOAD = {"provider": "google", "id_token": "google-id-token"}


@pytest.mark.django_db
@pytest.mark.usefixtures("client_urls")
class TestClientSocialProxy:
    def test_disabled_returns_404(self):
        resp = APIClient().post("/auth/token/social/", SOCIAL_PAYLOAD)
        assert resp.status_code == 404

    def test_missing_fields_returns_400(self, social_enabled):
        resp = APIClient().post("/auth/token/social/", {"provider": "google"})
        assert resp.status_code == 400

    def test_forwards_to_remote_and_returns_tokens(self, social_enabled, user):
        with responses_mock.RequestsMock() as rsps:
            _mock_remote(rsps, responses_mock.POST, REMOTE_SOCIAL, {"access": "a1", "refresh": "r1"})
            _mock_remote(
                rsps,
                responses_mock.GET,
                REMOTE_USER,
                {"id": user.id, "email": user.email},
            )

            resp = APIClient().post("/auth/token/social/", SOCIAL_PAYLOAD)

            assert resp.status_code == 200
            assert resp.json() == {"access": "a1", "refresh": "r1"}
            # The local user copy is synced, same as password login.
            assert User.objects.filter(email=user.email).exists()

    def test_nonce_forwarded_to_remote(self, social_enabled):
        with responses_mock.RequestsMock() as rsps:
            _mock_remote(rsps, responses_mock.POST, REMOTE_SOCIAL, {"access": "a1"})
            _mock_remote(
                rsps,
                responses_mock.GET,
                REMOTE_USER,
                {"id": 1, "email": "sync@example.com"},
            )

            resp = APIClient().post(
                "/auth/token/social/",
                {**SOCIAL_PAYLOAD, "nonce": "the-nonce"},
            )

            assert resp.status_code == 200
            body = json.loads(rsps.calls[0].request.body)
            assert body == {"provider": "google", "id_token": "google-id-token", "nonce": "the-nonce"}

    def test_remote_error_maps_to_401(self, social_enabled):
        with responses_mock.RequestsMock() as rsps:
            _mock_remote(
                rsps,
                responses_mock.POST,
                REMOTE_SOCIAL,
                {"id_token": ["Invalid id token."]},
                status=400,
            )

            resp = APIClient().post("/auth/token/social/", SOCIAL_PAYLOAD)

            assert resp.status_code == 401

    def test_remote_unreachable_maps_to_401(self, social_enabled):
        with responses_mock.RequestsMock() as rsps:
            rsps.add(
                responses_mock.POST,
                REMOTE_SOCIAL,
                body=requests.exceptions.ConnectionError("down"),
            )
            resp = APIClient().post("/auth/token/social/", SOCIAL_PAYLOAD)
            assert resp.status_code == 401


@pytest.mark.django_db
@pytest.mark.usefixtures("client_urls")
class TestClientSocialCookieMode:
    def test_refresh_hidden_from_body_and_set_as_cookie(self, social_enabled, cookie_mode, user):
        with responses_mock.RequestsMock() as rsps:
            _mock_remote(rsps, responses_mock.POST, REMOTE_SOCIAL, {"access": "a1", "refresh": "r1"})
            _mock_remote(
                rsps,
                responses_mock.GET,
                REMOTE_USER,
                {"id": user.id, "email": user.email},
            )

            resp = APIClient().post("/auth/token/social/", SOCIAL_PAYLOAD)

            assert resp.status_code == 200
            assert "refresh" not in resp.json()
            assert resp.cookies["refresh_token"].value == "r1"
            assert "HttpOnly" in resp.cookies["refresh_token"].OutputString()

    def test_csrf_rejected_without_token(self, social_enabled, cookie_mode):
        client = APIClient(enforce_csrf_checks=True)
        resp = client.post("/auth/token/social/", SOCIAL_PAYLOAD)
        assert resp.status_code == 403

    def test_csrf_accepted_with_token(self, social_enabled, cookie_mode, user):
        client = APIClient(enforce_csrf_checks=True)
        token = _get_csrf_token(client)

        with responses_mock.RequestsMock() as rsps:
            _mock_remote(rsps, responses_mock.POST, REMOTE_SOCIAL, {"access": "a1", "refresh": "r1"})
            _mock_remote(
                rsps,
                responses_mock.GET,
                REMOTE_USER,
                {"id": user.id, "email": user.email},
            )

            resp = client.post("/auth/token/social/", SOCIAL_PAYLOAD, HTTP_X_CSRFTOKEN=token)
            assert resp.status_code == 200

    def test_origin_rejected_when_allowlist_set(self, social_enabled, cookie_mode, monkeypatch):
        monkeypatch.setattr(api_settings, "ALLOWED_AUTH_ORIGINS", ["https://allowed.example.com"])
        resp = APIClient().post("/auth/token/social/", SOCIAL_PAYLOAD, HTTP_ORIGIN="https://evil.example.com")
        assert resp.status_code == 403
