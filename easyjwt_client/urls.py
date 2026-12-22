from django.urls import path
from django.contrib.auth.views import LoginView
from .views import (
    CSRFTokenView,
    TokenLogoutView,
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
    SocialTokenObtainView,
    PasswordChangeView,
    PasswordChangeDoneView,
    PasswordResetView,
)


urlpatterns = [
    path("csrf/", CSRFTokenView.as_view(), name="csrf_cookie"),
    path("token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("token/verify/", TokenVerifyView.as_view(), name="token_verify"),
    path("token/social/", SocialTokenObtainView.as_view(), name="token_obtain_social"),
    path("token/logout/", TokenLogoutView.as_view(), name="token_logout"),
    path("password-change/", PasswordChangeView.as_view(), name="password_change"),
    path("password-change/done/", PasswordChangeDoneView.as_view(), name="password_change_done"),
    path("password-reset/", PasswordResetView.as_view(), name="password_reset"),
    path("login/", LoginView.as_view(), name="login"),
]
