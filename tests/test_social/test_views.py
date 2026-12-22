import pytest
import jwt as pyjwt
from django.db import IntegrityError
from rest_framework.test import APIClient

from easyjwt_auth.settings import api_settings as auth_settings
from easyjwt_social.models import SocialAccount
from easyjwt_social.serializers import SocialTokenObtainSerializer
from easyjwt_social.settings import api_settings
from easyjwt_user.models import User

from .conftest import make_claims, make_id_token

SOCIAL_URL = "/auth/token/social/"


def _login(client, claims, key, **extra):
    payload = {"provider": "google", "id_token": make_id_token(claims, key)}
    payload.update(extra)
    return client.post(SOCIAL_URL, payload, format="json")


@pytest.mark.django_db
@pytest.mark.usefixtures("social_urls")
class TestSocialDisabled:
    """The SOCIAL_ENABLED master switch: off means the endpoint is invisible."""

    def test_post_returns_404(self):
        resp = APIClient().post(SOCIAL_URL, {"provider": "google", "id_token": "x"})
        assert resp.status_code == 404

    def test_get_returns_404(self):
        resp = APIClient().get(SOCIAL_URL)
        assert resp.status_code == 404


@pytest.mark.django_db
@pytest.mark.usefixtures("social_urls", "social_enabled", "mock_signing_key")
class TestSocialTokenObtainView:
    def test_enabled_get_returns_405(self):
        assert APIClient().get(SOCIAL_URL).status_code == 405

    def test_unknown_provider_returns_400(self):
        resp = APIClient().post(SOCIAL_URL, {"provider": "facebook", "id_token": "x"}, format="json")
        assert resp.status_code == 400
        assert "provider" in resp.json()

    def test_missing_id_token_returns_400(self):
        resp = APIClient().post(SOCIAL_URL, {"provider": "google"}, format="json")
        assert resp.status_code == 400

    def test_new_user_provisioned_with_tokens(self, rsa_private_key):
        claims = make_claims(
            sub="google-sub-1",
            email="new.social@example.com",
            given_name="Ada",
            family_name="Lovelace",
        )
        resp = _login(APIClient(), claims, rsa_private_key)

        assert resp.status_code == 200
        data = resp.json()
        assert "access" in data and "refresh" in data

        user = User.objects.get(email="new.social@example.com")
        assert user.first_name == "Ada"
        assert user.last_name == "Lovelace"
        # Social users have no password — no password can ever be brute-forced.
        assert user.has_usable_password() is False
        assert SocialAccount.objects.filter(provider="google", uid="google-sub-1", user=user).exists()

        # The issued access token carries the user id, same as password login.
        access_claims = pyjwt.decode(data["access"], options={"verify_signature": False})
        assert access_claims["user_id"] == user.id

    def test_existing_email_links_to_password_account(self, user, rsa_private_key):
        claims = make_claims(sub="google-sub-2", email=user.email)
        resp = _login(APIClient(), claims, rsa_private_key)

        assert resp.status_code == 200
        assert User.objects.filter(email=user.email).count() == 1
        assert SocialAccount.objects.get(provider="google", uid="google-sub-2").user == user

    def test_returning_identity_reuses_account(self, rsa_private_key):
        claims = make_claims(sub="google-sub-3", email="returning@example.com")
        _login(APIClient(), claims, rsa_private_key)
        _login(APIClient(), claims, rsa_private_key)

        assert SocialAccount.objects.filter(provider="google", uid="google-sub-3").count() == 1
        assert User.objects.filter(email="returning@example.com").count() == 1

    def test_invalid_signature_returns_400(self, other_private_key):
        resp = _login(APIClient(), make_claims(), other_private_key)
        assert resp.status_code == 400

    def test_expired_token_returns_400(self, rsa_private_key):
        import time

        claims = make_claims(exp=int(time.time() - 60))
        resp = _login(APIClient(), claims, rsa_private_key)
        assert resp.status_code == 400

    def test_wrong_audience_returns_400(self, rsa_private_key):
        resp = _login(APIClient(), make_claims(aud="other-client"), rsa_private_key)
        assert resp.status_code == 400

    def test_wrong_issuer_returns_400(self, rsa_private_key):
        resp = _login(APIClient(), make_claims(iss="https://evil.example.com"), rsa_private_key)
        assert resp.status_code == 400

    def test_nonce_roundtrip(self, rsa_private_key):
        claims = make_claims(nonce="mynonce")
        assert _login(APIClient(), claims, rsa_private_key, nonce="mynonce").status_code == 200

    def test_nonce_mismatch_returns_400(self, rsa_private_key):
        claims = make_claims(nonce="mynonce")
        resp = _login(APIClient(), claims, rsa_private_key, nonce="wrong")
        assert resp.status_code == 400

    def test_inactive_user_returns_401(self, inactive_user, rsa_private_key):
        claims = make_claims(sub="google-sub-4", email=inactive_user.email)
        resp = _login(APIClient(), claims, rsa_private_key)

        assert resp.status_code == 401
        assert resp.json()["detail"] == "No active account found with the given credentials"

    def test_email_unverified_rejected(self, rsa_private_key):
        claims = make_claims(email="unverified@example.com", email_verified=False)
        resp = _login(APIClient(), claims, rsa_private_key)
        assert resp.status_code == 400
        assert not User.objects.filter(email="unverified@example.com").exists()

    def test_email_verified_string_true_accepted(self, rsa_private_key):
        claims = make_claims(email="strver@example.com", email_verified="true")
        resp = _login(APIClient(), claims, rsa_private_key)
        assert resp.status_code == 200

    def test_missing_email_claim_rejected(self, rsa_private_key):
        claims = make_claims()
        del claims["email"]
        resp = _login(APIClient(), claims, rsa_private_key)
        assert resp.status_code == 400

    def test_update_last_login(self, monkeypatch, rsa_private_key):
        monkeypatch.setattr(auth_settings, "UPDATE_LAST_LOGIN", True)
        claims = make_claims(email="lastlogin@example.com")
        _login(APIClient(), claims, rsa_private_key)

        user = User.objects.get(email="lastlogin@example.com")
        assert user.last_login is not None


@pytest.mark.django_db
@pytest.mark.usefixtures("social_urls", "social_enabled", "mock_signing_key")
class TestLinkPolicies:
    def test_create_only_refuses_existing_email(self, user, monkeypatch, rsa_private_key):
        monkeypatch.setattr(api_settings, "SOCIAL_LINK_POLICY", "create_only")
        claims = make_claims(sub="google-sub-5", email=user.email)
        resp = _login(APIClient(), claims, rsa_private_key)

        assert resp.status_code == 400
        assert not SocialAccount.objects.filter(uid="google-sub-5").exists()

    def test_create_only_provisions_new_email(self, monkeypatch, rsa_private_key):
        monkeypatch.setattr(api_settings, "SOCIAL_LINK_POLICY", "create_only")
        claims = make_claims(sub="google-sub-6", email="fresh@example.com")
        assert _login(APIClient(), claims, rsa_private_key).status_code == 200

    def test_uid_only_ignores_email_match(self, user, monkeypatch, rsa_private_key):
        monkeypatch.setattr(api_settings, "SOCIAL_LINK_POLICY", "uid_only")
        # Unknown uid with an email that is taken: provisioning collides with
        # the unique email constraint, which must surface as 400, not 500.
        claims = make_claims(sub="google-sub-7", email=user.email)
        resp = _login(APIClient(), claims, rsa_private_key)
        assert resp.status_code == 400
        assert not SocialAccount.objects.filter(uid="google-sub-7").exists()

    def test_uid_only_provisions_new_email(self, monkeypatch, rsa_private_key):
        monkeypatch.setattr(api_settings, "SOCIAL_LINK_POLICY", "uid_only")
        claims = make_claims(sub="google-sub-8", email="uidonly@example.com")
        assert _login(APIClient(), claims, rsa_private_key).status_code == 200

    def test_uid_only_signs_in_known_uid(self, monkeypatch, rsa_private_key):
        monkeypatch.setattr(api_settings, "SOCIAL_LINK_POLICY", "uid_only")
        claims = make_claims(sub="google-sub-9", email="uid9@example.com")
        assert _login(APIClient(), claims, rsa_private_key).status_code == 200

        # Email changes at the provider (e.g. relay) must not break login:
        # the uid is the stable key.
        claims2 = make_claims(sub="google-sub-9", email="changed@example.com")
        assert _login(APIClient(), claims2, rsa_private_key).status_code == 200
        assert User.objects.filter(email="uid9@example.com").exists()

    def test_allow_signup_false_blocks_provisioning(self, monkeypatch, rsa_private_key):
        monkeypatch.setattr(api_settings, "SOCIAL_ALLOW_SIGNUP", False)
        claims = make_claims(sub="google-sub-10", email="nosignup@example.com")
        resp = _login(APIClient(), claims, rsa_private_key)

        assert resp.status_code == 401
        assert not User.objects.filter(email="nosignup@example.com").exists()

    def test_allow_signup_false_still_links_existing_user(self, user, monkeypatch, rsa_private_key):
        monkeypatch.setattr(api_settings, "SOCIAL_ALLOW_SIGNUP", False)
        claims = make_claims(sub="google-sub-11", email=user.email)
        resp = _login(APIClient(), claims, rsa_private_key)
        assert resp.status_code == 200


@pytest.mark.django_db
@pytest.mark.usefixtures("social_urls", "social_enabled", "mock_signing_key")
class TestLinkingRaces:
    """Concurrent-request races must degrade to links or 400s, never 500s."""

    def test_provision_integrity_error_relinks_existing_user(self, user, monkeypatch, rsa_private_key):
        # First lookup misses (simulating a request that started before the
        # account existed); create_user then trips the unique constraint; the
        # retry lookup finds the concurrently-created account and links it.
        calls = {"n": 0}

        def flaky_find(self, email):
            calls["n"] += 1
            return None if calls["n"] == 1 else user

        def raise_integrity(*args, **kwargs):
            raise IntegrityError("UNIQUE constraint failed")

        monkeypatch.setattr(SocialTokenObtainSerializer, "_find_user_by_email", flaky_find)
        monkeypatch.setattr(User.objects, "create_user", raise_integrity)

        claims = make_claims(sub="google-sub-12", email=user.email)
        resp = _login(APIClient(), claims, rsa_private_key)

        assert resp.status_code == 200
        assert SocialAccount.objects.get(uid="google-sub-12").user == user

    def test_link_integrity_error_adopts_surviving_row(self, user, monkeypatch):
        # A concurrent request already inserted the same (provider, uid);
        # the unique constraint fires on create, and the surviving row is
        # adopted instead of erroring.
        def raise_integrity(*args, **kwargs):
            raise IntegrityError("UNIQUE constraint failed")

        survivor = User.objects.create_user(email="survivor@example.com", password=None)
        claims = {"sub": "google-sub-13"}
        SocialAccount.objects.create(provider="google", uid="google-sub-13", user=survivor)
        monkeypatch.setattr(SocialAccount.objects, "create", raise_integrity)

        serializer = SocialTokenObtainSerializer()
        result = serializer._link(user, "google", claims)

        assert result == user


@pytest.mark.django_db
@pytest.mark.usefixtures("social_urls", "social_enabled", "mock_signing_key")
class TestUnknownProviderGuard:
    def test_provider_in_settings_but_not_registry_fails_closed(self, monkeypatch, rsa_private_key):
        # ChoiceField accepts it (it is in SOCIAL_PROVIDERS) but the registry
        # has no entry: the serializer must refuse rather than crash.
        monkeypatch.setattr(api_settings, "SOCIAL_PROVIDERS", ("ghost",))
        serializer = SocialTokenObtainSerializer(
            data={"provider": "ghost", "id_token": make_id_token(make_claims(), rsa_private_key)}
        )
        assert not serializer.is_valid()
        assert serializer.errors["non_field_errors"] == ["Unknown provider."]
