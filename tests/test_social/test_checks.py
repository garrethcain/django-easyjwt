import pytest
from django.conf import settings as django_settings
from django.test import override_settings

from easyjwt_social import checks
from easyjwt_social.settings import api_settings

INSTALLED_WITHOUT_AUTH = [app for app in django_settings.INSTALLED_APPS if app != "easyjwt_auth"]


@pytest.fixture
def social_enabled(monkeypatch):
    monkeypatch.setattr(api_settings, "SOCIAL_ENABLED", True)


class TestCheckGating:
    def test_all_checks_silent_when_disabled(self, monkeypatch):
        # A private deployment keeping the endpoint off must see no noise,
        # even with wildly broken social settings.
        monkeypatch.setattr(api_settings, "SOCIAL_GOOGLE_CLIENT_ID", None)
        monkeypatch.setattr(api_settings, "SOCIAL_LINK_POLICY", "bogus")
        monkeypatch.setattr(api_settings, "SOCIAL_PROVIDERS", "not-a-list")
        monkeypatch.setattr(checks, "has_cryptography", lambda: False)
        assert checks.check_social_config(None) == []


class TestCheckSocialConfig:
    def test_valid_configuration_passes(self, social_enabled):
        assert checks.check_social_config(None) == []

    def test_e001_missing_easyjwt_auth(self, social_enabled):
        with override_settings(INSTALLED_APPS=INSTALLED_WITHOUT_AUTH):
            errors = checks.check_social_config(None)
        assert "easyjwt_social.E001" in [e.id for e in errors]

    def test_e002_cryptography_missing(self, social_enabled, monkeypatch):
        monkeypatch.setattr(checks, "has_cryptography", lambda: False)
        errors = checks.check_social_config(None)
        assert "easyjwt_social.E002" in [e.id for e in errors]

    def test_e003_unknown_provider(self, social_enabled, monkeypatch):
        monkeypatch.setattr(api_settings, "SOCIAL_PROVIDERS", ("google", "apple"))
        errors = checks.check_social_config(None)
        ids = [e.id for e in errors]
        assert "easyjwt_social.E003" in ids
        assert "apple" in errors[0].msg

    def test_e003_providers_as_string(self, social_enabled, monkeypatch):
        monkeypatch.setattr(api_settings, "SOCIAL_PROVIDERS", "google")
        errors = checks.check_social_config(None)
        assert "easyjwt_social.E003" in [e.id for e in errors]

    def test_w001_empty_providers(self, social_enabled, monkeypatch):
        monkeypatch.setattr(api_settings, "SOCIAL_PROVIDERS", ())
        errors = checks.check_social_config(None)
        assert "easyjwt_social.W001" in [e.id for e in errors]

    def test_e004_missing_client_id(self, social_enabled, monkeypatch):
        monkeypatch.setattr(api_settings, "SOCIAL_GOOGLE_CLIENT_ID", None)
        errors = checks.check_social_config(None)
        assert "easyjwt_social.E004" in [e.id for e in errors]

    def test_e004_empty_string_client_id(self, social_enabled, monkeypatch):
        monkeypatch.setattr(api_settings, "SOCIAL_GOOGLE_CLIENT_ID", "")
        errors = checks.check_social_config(None)
        assert "easyjwt_social.E004" in [e.id for e in errors]

    def test_e004_accepts_tuple_of_client_ids(self, social_enabled, monkeypatch):
        monkeypatch.setattr(api_settings, "SOCIAL_GOOGLE_CLIENT_ID", ("client-a", "client-b"))
        assert checks.check_social_config(None) == []

    def test_e005_invalid_link_policy(self, social_enabled, monkeypatch):
        monkeypatch.setattr(api_settings, "SOCIAL_LINK_POLICY", "match_by_vibes")
        errors = checks.check_social_config(None)
        assert "easyjwt_social.E005" in [e.id for e in errors]
