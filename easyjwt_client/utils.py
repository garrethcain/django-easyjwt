import json
import logging

import requests
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.utils.module_loading import import_string
from rest_framework import exceptions

from .settings import api_settings

logger = logging.getLogger("easyjwt_client")

User = get_user_model()


class TokenManager:
    """
    A tidy class to abstract some of the token
    auth, verification, and refreshing from the views.
    """

    username_field = get_user_model().USERNAME_FIELD

    @staticmethod
    def _handle_request_error(e: Exception) -> None:
        """Shared error handler for HTTP request exceptions."""
        if isinstance(e, requests.exceptions.ConnectionError):
            logger.warning("Connection error to auth service: %s", e)
            raise exceptions.AuthenticationFailed("Authentication Service Connection Error.") from e
        elif isinstance(e, requests.exceptions.Timeout):
            logger.warning("Timeout connecting to auth service: %s", e)
            raise exceptions.AuthenticationFailed("Authentication Service Timed Out.") from e
        elif isinstance(e, requests.RequestException):
            logger.warning("Request error contacting auth service: %s", e)
            raise exceptions.AuthenticationFailed("Authentication Service Request Error.") from e
        raise e

    @staticmethod
    def _get_request_settings() -> tuple:
        """Get common request settings from api_settings."""
        return (
            api_settings.REMOTE_AUTH_REQUEST_TIMEOUT,
            api_settings.REMOTE_AUTH_SSL_VERIFY,
        )

    def __request(self, path, payload, extra_headers=None) -> dict:
        root_url = api_settings.REMOTE_AUTH_SERVICE_URL
        timeout = api_settings.REMOTE_AUTH_REQUEST_TIMEOUT
        ssl_verify = api_settings.REMOTE_AUTH_SSL_VERIFY
        headers = {
            "content-type": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)

        try:
            response = requests.post(
                f"{root_url}{path}",
                json=payload,
                headers=headers,
                timeout=timeout,
                verify=ssl_verify,
            )
        except requests.exceptions.ConnectionError as e:
            logger.warning("Connection error to auth service: %s", e)
            raise exceptions.AuthenticationFailed("Authentication Service Connection Error.") from e
        except requests.exceptions.Timeout as e:
            logger.warning("Timeout connecting to auth service: %s", e)
            raise exceptions.AuthenticationFailed("Authentication Service Timed Out.") from e
        except requests.RequestException as e:
            logger.warning("Request error contacting auth service: %s", e)
            raise exceptions.AuthenticationFailed("Authentication Service Request Error.") from e

        content_type = response.headers.get("Content-Type")
        if content_type != "application/json":
            raise exceptions.AuthenticationFailed(
                "Authentication Service response has incorrect content-type. "
                f"Expected application/json but received {content_type}"
            )

        if response.status_code not in [200, 201]:
            try:
                error_detail = response.json()
            except ValueError:
                error_detail = "Authentication service returned an error."
            raise exceptions.AuthenticationFailed(
                error_detail,
                code="authentication_failed",
            )
        try:
            return response.json()
        except ValueError:
            raise exceptions.AuthenticationFailed("Authentication service returned an invalid response.")

    def password_change(self, email, password, new_password):
        payload = dict(
            email=email,
            password=password,
            new_password=new_password,
        )
        path = api_settings.REMOTE_AUTH_SERVICE_PASSWORD_CHANGE_PATH
        return self.__request(path, payload)

    def verify(self, token) -> dict:
        """
        Verifies a token against the remote Auth-Service.
        """
        path = api_settings.REMOTE_AUTH_SERVICE_VERIFY_PATH
        payload = {"token": token}
        return self.__request(path, payload)

    def refresh(self, refresh) -> dict:
        """
        Returns an Access token by refreshing with the Refresh token
        against the remote Auth-Service.
        """
        path = api_settings.REMOTE_AUTH_SERVICE_REFRESH_PATH
        payload = {"refresh": refresh}

        return self.__request(path, payload)

    def blacklist(self, refresh) -> dict:
        """
        Blacklists a Refresh token against the remote Auth-Service.

        Requires the ``easyjwt_auth.token_blacklist`` app to be installed on
        the auth-service and the ``token/blacklist/`` route to be exposed.
        """
        path = api_settings.REMOTE_AUTH_SERVICE_BLACKLIST_PATH
        payload = {"refresh": refresh}

        return self.__request(path, payload)

    def social_auth(self, provider, id_token, nonce=None, create_local_user=True):
        """
        Exchanges a provider ID token (e.g. from Google Identity Services)
        for an Access & Refresh token pair against the remote Auth-Service,
        which validates the token against the provider's JWKS. Requires
        SOCIAL_ENABLED on both this service and the auth-service.
        """
        path = api_settings.REMOTE_AUTH_SERVICE_SOCIAL_PATH
        payload = {"provider": provider, "id_token": id_token}
        if nonce is not None:
            payload["nonce"] = nonce

        tokens = self.__request(path, payload)

        if create_local_user:
            _ = self._create_or_update_user(tokens)
        return tokens

    def authenticate(self, create_local_user=True, *args, **kwargs):
        """
        Returns an Access & Refresh token if authenticated against the remote
        Authentication-Service.
        """
        path = api_settings.REMOTE_AUTH_SERVICE_TOKEN_PATH
        payload = {
            self.username_field: kwargs[self.username_field],
            "password": kwargs.get("password"),
        }
        tokens = self.__request(path, payload)

        if create_local_user:
            _ = self._create_or_update_user(tokens)
        return tokens

    def _create_or_update_user(self, tokens):
        auth_header_types = api_settings.AUTH_HEADER_TYPES
        root_url = api_settings.REMOTE_AUTH_SERVICE_URL
        path = api_settings.REMOTE_AUTH_SERVICE_USER_PATH
        timeout, ssl_verify = self._get_request_settings()

        headers: dict[str, str] = {
            "Authorization": f"{auth_header_types[0]} {tokens.get('access') if isinstance(tokens, dict) else tokens}",
            "content-type": "application/json",
        }

        request = requests.Request("GET", f"{root_url}{path}", data={}, headers=headers)
        prepped = request.prepare()
        prepped.headers.update(headers)

        with requests.Session() as session:
            try:
                response = session.send(prepped, timeout=timeout, verify=ssl_verify)
            except requests.RequestException as e:
                self._handle_request_error(e)

        if response.status_code != 200:
            logger.warning(
                "Auth service returned %s for user details: %s",
                response.status_code,
                response.text,
            )
            raise exceptions.AuthenticationFailed("Authentication service returned an error.")

        try:
            user_dict = response.json()
        except ValueError:
            raise exceptions.AuthenticationFailed("Authentication service returned an invalid user response.")
        try:
            existing_user = User.objects.get(**{self.username_field: user_dict[self.username_field]})
        except User.DoesNotExist:
            existing_user = None

        is_new_user = existing_user is None

        try:
            serializer = import_string(api_settings.USER_MODEL_SERIALIZER)
            s = serializer(
                existing_user,
                data=user_dict,
                context={
                    "user_id_field": api_settings.USER_ID_CLAIM,
                    "raw_data": user_dict,
                },
            )
            if not s.is_valid(raise_exception=False):
                logger.error(
                    "USER_MODEL_SERIALIZER %s validation failed: %s",
                    api_settings.USER_MODEL_SERIALIZER,
                    s.errors,
                )
                raise exceptions.AuthenticationFailed(
                    f"Integrity error with USER_MODEL_SERIALIZER: {api_settings.USER_MODEL_SERIALIZER} "
                    "failed to parse the received payload from the auth server."
                )
            user = s.save()
        except ImportError:
            msg = f"Could not import serializer '{api_settings.USER_MODEL_SERIALIZER}'"
            raise ImportError(msg)
        except IntegrityError as e:
            logger.error("Integrity error creating/updating user: %s", e)
            raise exceptions.AuthenticationFailed(
                f"Integrity error with user from Authentication Service. Different User models? {e}"
            ) from e
        return (user, is_new_user)
