from django.http import Http404
from django.utils.module_loading import import_string
from rest_framework import generics, status
from rest_framework.response import Response

from easyjwt_auth.authentication import AUTH_HEADER_TYPES

from .settings import api_settings


class SocialTokenObtainView(generics.GenericAPIView):
    """Exchange a provider ID token for an EasyJWT token pair.

    Mirrors TokenViewBase: anonymous access, serializer resolved at runtime
    from SOCIAL_TOKEN_OBTAIN_SERIALIZER. Returns the same {access, refresh}
    shape as the password token endpoint.
    """

    permission_classes = ()
    authentication_classes = ()

    www_authenticate_realm = "api"

    def initial(self, request, *args, **kwargs):
        # Master switch: a disabled endpoint must 404 rather than 401/400 so
        # its existence is not advertised to probes. Checked in initial() so
        # it covers every HTTP method.
        if not api_settings.SOCIAL_ENABLED:
            raise Http404
        super().initial(request, *args, **kwargs)

    def get_serializer_class(self):
        serializer_path = api_settings.SOCIAL_TOKEN_OBTAIN_SERIALIZER
        try:
            return import_string(serializer_path)
        except ImportError:
            msg = f"Could not import serializer '{serializer_path}'"
            raise ImportError(msg)

    def get_authenticate_header(self, request) -> str:
        return '{} realm="{}"'.format(
            AUTH_HEADER_TYPES[0],
            self.www_authenticate_realm,
        )

    def post(self, request, *args, **kwargs) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


token_obtain_social = SocialTokenObtainView.as_view()
