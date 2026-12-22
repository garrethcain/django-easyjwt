from django.conf import settings as django_settings
from django.core.checks import Error, Warning, register

from .providers import PROVIDERS
from .settings import VALID_LINK_POLICIES, api_settings


def has_cryptography() -> bool:
    """Indirection so the check (and its tests) can simulate the package
    being absent without uninstalling it."""
    try:
        import cryptography  # noqa: F401
    except ImportError:
        return False
    return True


def _valid_audience(value) -> bool:
    if isinstance(value, str):
        return bool(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        return bool(value) and all(isinstance(entry, str) and entry for entry in value)
    return False


@register()
def check_social_config(app_configs, **kwargs):
    """System checks for social login.

    Everything is gated on SOCIAL_ENABLED: deployments that have not
    enabled social login must see zero noise from these checks, so a
    private system keeping the endpoint disabled is never nagged about
    Google client IDs or the cryptography dependency.
    """
    if not getattr(api_settings, "SOCIAL_ENABLED", False):
        return []

    errors = []

    # E001: easyjwt_social issues EasyJWT tokens, so easyjwt_auth must be
    # installed alongside it on the auth-service.
    if "easyjwt_auth" not in django_settings.INSTALLED_APPS:
        errors.append(
            Error(
                "easyjwt_social requires easyjwt_auth in INSTALLED_APPS.",
                hint="easyjwt_social mints easyjwt_auth tokens and reads its EASY_JWT settings.",
                id="easyjwt_social.E001",
            )
        )

    # E002: RS256 verification needs the cryptography package (PyJWT raises
    # at decode time otherwise, turning every login into a 500).
    if not has_cryptography():
        errors.append(
            Error(
                "SOCIAL_ENABLED is True but the 'cryptography' package is not installed.",
                hint="Install the social extra: uv add 'django-easyjwt[social]'",
                id="easyjwt_social.E002",
            )
        )

    # E003: SOCIAL_PROVIDERS must be a collection of known provider names.
    providers = api_settings.SOCIAL_PROVIDERS
    if isinstance(providers, str) or not hasattr(providers, "__iter__"):
        errors.append(
            Error(
                "SOCIAL_PROVIDERS must be a list/tuple of provider names, not a single string.",
                id="easyjwt_social.E003",
            )
        )
    else:
        for name in providers:
            if name not in PROVIDERS:
                errors.append(
                    Error(
                        f"SOCIAL_PROVIDERS contains unknown provider '{name}'.",
                        hint=f"Known providers: {', '.join(sorted(PROVIDERS))}.",
                        id="easyjwt_social.E003",
                    )
                )
        if not providers:
            errors.append(
                Warning(
                    "SOCIAL_ENABLED is True but SOCIAL_PROVIDERS is empty; no provider can log in.",
                    id="easyjwt_social.W001",
                )
            )

        # E004: each enabled provider needs its audience configured, or
        # every login for it fails at runtime.
        for name in providers:
            provider = PROVIDERS.get(name)
            if provider is None:
                continue
            audience = getattr(api_settings, provider.audience_setting, None)
            if not _valid_audience(audience):
                errors.append(
                    Error(
                        f"EASY_JWT setting '{provider.audience_setting}' is required "
                        f"when provider '{name}' is enabled.",
                        hint="Set it to the OAuth client ID of the frontend app.",
                        id="easyjwt_social.E004",
                    )
                )

    # E005: an unknown link policy would silently never match at runtime.
    if api_settings.SOCIAL_LINK_POLICY not in VALID_LINK_POLICIES:
        errors.append(
            Error(
                f"SOCIAL_LINK_POLICY '{api_settings.SOCIAL_LINK_POLICY}' is invalid.",
                hint=f"Valid policies: {', '.join(VALID_LINK_POLICIES)}.",
                id="easyjwt_social.E005",
            )
        )

    return errors
