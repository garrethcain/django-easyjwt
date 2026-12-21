import logging
from typing import Any, Dict

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.db import IntegrityError, transaction
from rest_framework import exceptions, serializers

from easyjwt_auth.settings import api_settings as auth_settings
from easyjwt_auth.tokens import RefreshToken

from .models import SocialAccount
from .providers import PROVIDERS
from .settings import (
    LINK_POLICY_CREATE_OR_LINK,
    LINK_POLICY_CREATE_ONLY,
    LINK_POLICY_UID_ONLY,
    api_settings,
)
from .validation import SocialTokenError, validate_id_token

logger = logging.getLogger("easyjwt_social")


def _is_email_verified(claims: Dict[str, Any]) -> bool:
    # Providers have historically shipped this claim as both a bool and the
    # strings "true"/"false", so normalize before trusting it.
    value = claims.get("email_verified", False)
    return value is True or (isinstance(value, str) and value.lower() == "true")


def _extra_data(claims: Dict[str, Any]) -> Dict[str, Any]:
    """Snapshot of the profile claims worth persisting alongside the link."""
    keys = ("email", "email_verified", "name", "given_name", "family_name", "picture")
    return {key: claims.get(key) for key in keys}


class SocialTokenObtainSerializer(serializers.Serializer):
    """Exchange a provider ID token for an EasyJWT token pair.

    The response shape matches the password token endpoint ({access,
    refresh}) so client-services, refresh, blacklisting and cookie mode all
    behave identically for social logins.
    """

    default_error_messages = {
        "no_active_account": "No active account found with the given credentials",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Choices resolved at instantiation so runtime EASY_JWT changes
        # (setting_changed reload) are honored, mirroring the dynamic
        # username_field pattern of TokenObtainSerializer.
        self.fields["provider"] = serializers.ChoiceField(
            choices=api_settings.SOCIAL_PROVIDERS, write_only=True
        )
        self.fields["id_token"] = serializers.CharField(write_only=True)
        self.fields["nonce"] = serializers.CharField(required=False, write_only=True)

    def validate(self, attrs: Dict[str, Any]) -> Dict[str, str]:
        provider_name = attrs["provider"]
        provider = PROVIDERS.get(provider_name)
        if provider is None:
            # Unreachable through the views (ChoiceField) and guarded by the
            # E003 check; kept so direct serializer use fails closed.
            raise serializers.ValidationError("Unknown provider.")

        try:
            claims = validate_id_token(provider, attrs["id_token"], nonce=attrs.get("nonce"))
        except SocialTokenError as exc:
            raise serializers.ValidationError(str(exc)) from exc

        user = self._resolve_user(provider_name, claims)

        if not auth_settings.USER_AUTHENTICATION_RULE(user):
            # Same rule and message as password login so the response does
            # not reveal whether the identity was recognized.
            raise exceptions.AuthenticationFailed(
                self.error_messages["no_active_account"],
                "no_active_account",
            )

        refresh = RefreshToken.for_user(user)
        data = {"refresh": str(refresh), "access": str(refresh.access_token)}

        if auth_settings.UPDATE_LAST_LOGIN:
            update_last_login(None, user)

        return data

    def _resolve_user(self, provider_name: str, claims: Dict[str, Any]):
        """Map a verified provider identity onto a local user.

        Resolution order: a known (provider, uid) link always wins — the
        subject id is the only permanent identifier. Otherwise the
        SOCIAL_LINK_POLICY decides whether the verified email may match an
        existing account or a new user must be provisioned.
        """
        account = (
            SocialAccount.objects.select_related("user")
            .filter(provider=provider_name, uid=claims["sub"])
            .first()
        )
        if account is not None:
            # Keep extra_data fresh; the profile may have changed at the
            # provider since the last login.
            account.extra_data = _extra_data(claims)
            account.save(update_fields=["extra_data", "modified_date"])
            return account.user

        policy = api_settings.SOCIAL_LINK_POLICY
        email = claims.get("email")

        if email and _is_email_verified(claims) and policy != LINK_POLICY_UID_ONLY:
            existing = self._find_user_by_email(email)
            if existing is not None:
                if policy == LINK_POLICY_CREATE_ONLY:
                    raise serializers.ValidationError("An account with this email already exists.")
                return self._link(existing, provider_name, claims)

        return self._provision(provider_name, claims)

    def _find_user_by_email(self, email: str):
        User = get_user_model()
        # Email matching uses USERNAME_FIELD: the library's flows key users
        # on that field and the bundled easyjwt_user model sets it to email,
        # which is what the provider supplies.
        try:
            return User.objects.get(**{User.USERNAME_FIELD: email})
        except User.DoesNotExist:
            return None

    def _provision(self, provider_name: str, claims: Dict[str, Any]):
        if not api_settings.SOCIAL_ALLOW_SIGNUP:
            # Same message as an unrecognized identity: sign-up being
            # disabled must not confirm which identities exist.
            raise exceptions.AuthenticationFailed(
                self.error_messages["no_active_account"],
                "no_active_account",
            )
        email = claims.get("email")
        if not email or not _is_email_verified(claims):
            # Without a provider-verified email there is no safe value to
            # key the new local account on.
            raise serializers.ValidationError("Provider did not return a verified email.")

        User = get_user_model()
        try:
            # atomic() provides a savepoint: on IntegrityError the broken
            # statement is rolled back and the connection stays usable, so
            # the handler below can safely re-query (required under
            # ATOMIC_REQUESTS and in transactional tests).
            with transaction.atomic():
                user = User.objects.create_user(
                    **{User.USERNAME_FIELD: email},
                    password=None,
                    first_name=claims.get("given_name", ""),
                    last_name=claims.get("family_name", ""),
                )
        except IntegrityError as exc:
            # The unique email constraint raced us: either a concurrent
            # login for the same address, or an email we could not match
            # (unverified under a no-link policy). Re-link when the policy
            # allows it; otherwise surface a 400 rather than a 500.
            if api_settings.SOCIAL_LINK_POLICY == LINK_POLICY_CREATE_OR_LINK:
                user = self._find_user_by_email(email)
                if user is not None:
                    return self._link(user, provider_name, claims)
            raise serializers.ValidationError("An account with this email already exists.") from exc

        logger.info("Provisioned user from provider '%s'", provider_name)
        return self._link(user, provider_name, claims)

    def _link(self, user, provider_name: str, claims: Dict[str, Any]):
        try:
            # Savepoint for the same reason as _provision: the except branch
            # re-queries, which a broken transaction would reject.
            with transaction.atomic():
                SocialAccount.objects.create(
                    user=user,
                    provider=provider_name,
                    uid=claims["sub"],
                    extra_data=_extra_data(claims),
                )
        except IntegrityError:
            # A concurrent request linked this identity first; the unique
            # (provider, uid) constraint means the surviving row is the same
            # identity, so adopt it instead of failing.
            SocialAccount.objects.get(provider=provider_name, uid=claims["sub"])
        return user
