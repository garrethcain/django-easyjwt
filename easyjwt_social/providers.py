from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class ProviderConfig:
    """Static configuration for one external identity provider.

    `nonce_style` controls how a caller-supplied nonce is compared against
    the token's `nonce` claim: Google embeds the raw value, while Apple (a
    future provider) embeds the SHA-256 hex digest of it.
    """

    name: str
    jwks_uri: str
    issuer: Tuple[str, ...]
    audience_setting: str
    algorithm: str = "RS256"
    nonce_style: str = "raw"


GOOGLE = ProviderConfig(
    name="google",
    jwks_uri="https://www.googleapis.com/oauth2/v3/certs",
    # Google has historically issued ID tokens with either spelling of the
    # issuer; both are accepted, everything else is rejected.
    issuer=("https://accounts.google.com", "accounts.google.com"),
    audience_setting="SOCIAL_GOOGLE_CLIENT_ID",
)

PROVIDERS = {
    GOOGLE.name: GOOGLE,
}
