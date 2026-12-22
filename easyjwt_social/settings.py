from django.conf import settings
from django.test.signals import setting_changed
from rest_framework.settings import APISettings as _APISettings


USER_SETTINGS = getattr(settings, "EASY_JWT", None)

# Account-linking policies, set on SOCIAL_LINK_POLICY:
#   create_or_link_by_email: match an existing local user by the
#       provider-verified email and link the social identity to it;
#       provision a new user when no match exists (default).
#   create_only: never link to an existing email account — refuse with a
#       400 when the email is already registered; provision new users only.
#   uid_only: ignore email entirely; only recognized (provider, uid)
#       identities may sign in. New identities are provisioned without an
#       email match, refusing when the email is taken.
LINK_POLICY_CREATE_OR_LINK = "create_or_link_by_email"
LINK_POLICY_CREATE_ONLY = "create_only"
LINK_POLICY_UID_ONLY = "uid_only"

VALID_LINK_POLICIES = (
    LINK_POLICY_CREATE_OR_LINK,
    LINK_POLICY_CREATE_ONLY,
    LINK_POLICY_UID_ONLY,
)

DEFAULTS = {
    # Master switch. Opt-in and default False so a private deployment that
    # includes easyjwt_social.urls still gets 404s from the endpoint until it
    # explicitly enables social login. Flipping this to False at runtime does
    # NOT revoke JWTs already issued to social users — refresh tokens are
    # revoked through the existing blacklist machinery.
    "SOCIAL_ENABLED": False,
    # Providers this auth-service accepts. Names must exist in the provider
    # registry (easyjwt_social.providers). Extension point for future
    # providers, e.g. Apple.
    "SOCIAL_PROVIDERS": ("google",),
    # Expected audience(s) of Google ID tokens: the OAuth client ID(s) of the
    # frontend app(s) allowed to log users in. String or tuple of strings.
    "SOCIAL_GOOGLE_CLIENT_ID": None,
    "SOCIAL_LINK_POLICY": LINK_POLICY_CREATE_OR_LINK,
    # When False, only identities that can be linked to an existing local
    # account may sign in; no just-in-time user provisioning.
    "SOCIAL_ALLOW_SIGNUP": True,
    # HTTP timeout (seconds) for fetching the provider JWKS.
    "SOCIAL_JWKS_TIMEOUT": 10,
    # Leeway (seconds) tolerated when checking provider token expiry,
    # guarding against clock skew between this service and the provider.
    "SOCIAL_LEEWAY": 0,
    "SOCIAL_TOKEN_OBTAIN_SERIALIZER": "easyjwt_social.serializers.SocialTokenObtainSerializer",
}

# Deliberately NOT import strings: the view resolves the path at runtime
# with import_string, mirroring easyjwt_auth's TOKEN_*_SERIALIZER handling.
IMPORT_STRINGS = ()

api_settings = _APISettings(USER_SETTINGS, DEFAULTS, IMPORT_STRINGS)


def reload_api_settings(*args, **kwargs):
    global api_settings
    setting, value = kwargs["setting"], kwargs["value"]
    if setting == "EASY_JWT":
        api_settings = _APISettings(value, DEFAULTS, IMPORT_STRINGS)


setting_changed.connect(reload_api_settings)
