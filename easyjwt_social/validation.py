import hashlib
import logging
from typing import Any, Dict, Optional
from urllib.error import URLError

import jwt

from .providers import ProviderConfig
from .settings import api_settings

logger = logging.getLogger("easyjwt_social")


class SocialTokenError(Exception):
    """A provider ID token failed validation.

    The message is safe to surface to the client (it never contains
    provider internals or raw exception detail); specifics are logged
    server-side instead.
    """


_jwk_clients: Dict[str, jwt.PyJWKClient] = {}


def _get_jwk_client(jwks_uri: str, timeout: float) -> jwt.PyJWKClient:
    # One client per JWKS URI, cached for the process: PyJWKClient keeps the
    # fetched JWK set for `lifespan` seconds, so this avoids re-fetching
    # Google's keys on every login while still rotating them periodically.
    client = _jwk_clients.get(jwks_uri)
    if client is None:
        client = jwt.PyJWKClient(jwks_uri, timeout=timeout)
        _jwk_clients[jwks_uri] = client
    return client


def get_signing_key(jwks_uri: str, id_token: str, timeout: float):
    """Resolve the JWKS signing key matching the token's `kid` header."""
    return _get_jwk_client(jwks_uri, timeout).get_signing_key_from_jwt(id_token)


def _expected_audience(provider: ProviderConfig):
    return getattr(api_settings, provider.audience_setting, None)


def _validate_iss(provider: ProviderConfig, claims: Dict[str, Any]) -> None:
    # PyJWT's `issuer` parameter only accepts a single value on the versions
    # this package supports, so multi-form issuers (Google) are checked here.
    if claims["iss"] not in provider.issuer:
        logger.info("ID token issuer rejected for provider '%s'", provider.name)
        raise SocialTokenError("Invalid id token.")


def _validate_nonce(provider: ProviderConfig, claims: Dict[str, Any], nonce: Optional[str]) -> None:
    # The nonce is optional: only callers who sent one during the provider
    # handshake pass it here, and it must then round-trip in the token.
    if nonce is None:
        return
    token_nonce = claims.get("nonce")
    if provider.nonce_style == "sha256":
        expected = hashlib.sha256(nonce.encode()).hexdigest()
    else:
        expected = nonce
    if token_nonce != expected:
        logger.info("ID token nonce mismatch for provider '%s'", provider.name)
        raise SocialTokenError("Invalid id token.")


def _validate_azp(provider: ProviderConfig, claims: Dict[str, Any], audience) -> None:
    # With a single configured audience, the `aud` check performed by
    # PyJWT is sufficient. When several client IDs are accepted, the token's
    # `azp` (authorized party) identifies which one actually requested it,
    # so Google requires it to be one of the accepted values.
    if not isinstance(audience, (list, tuple, set, frozenset)):
        return
    azp = claims.get("azp")
    if azp is not None and azp not in audience:
        logger.info("ID token azp rejected for provider '%s'", provider.name)
        raise SocialTokenError("Invalid id token.")


def validate_id_token(provider: ProviderConfig, id_token: str, nonce: Optional[str] = None) -> Dict[str, Any]:
    """Verify a provider ID token and return its claims.

    Signature (via the provider JWKS), expiry, audience, issuer and nonce
    are all checked. Raises SocialTokenError on any failure.
    """
    audience = _expected_audience(provider)
    if not audience:
        # Unreachable through the views when the E004 system check passes;
        # guarded so a misconfigured provider fails closed rather than
        # skipping audience verification.
        logger.warning("Provider '%s' has no audience configured", provider.name)
        raise SocialTokenError("Provider is not configured.")

    try:
        signing_key = get_signing_key(provider.jwks_uri, id_token, api_settings.SOCIAL_JWKS_TIMEOUT)
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=[provider.algorithm],
            audience=audience,
            leeway=api_settings.SOCIAL_LEEWAY,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except (jwt.PyJWTError, URLError) as e:
        # PyJWTError covers signature/claims/JWCS errors; URLError covers
        # network failures that PyJWKClient lets escape on some versions.
        logger.info("ID token validation failed for provider '%s': %s", provider.name, e)
        raise SocialTokenError("Invalid id token.") from e

    _validate_iss(provider, claims)
    _validate_nonce(provider, claims, nonce)
    _validate_azp(provider, claims, audience)

    return claims
