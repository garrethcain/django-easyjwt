from datetime import timedelta

SECRET_KEY = "test-secret-key-for-testing-only-do-not-use-in-production"
DEBUG = True
ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.admin",
    "rest_framework",
    "easyjwt_auth",
    "easyjwt_auth.token_blacklist",
    "easyjwt_social",
    "easyjwt_client",
    "easyjwt_user",
]

MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "easyjwt_auth.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

AUTH_USER_MODEL = "easyjwt_user.User"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ("easyjwt_auth.authentication.JWTAuthentication",),
}

EASY_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": False,
    "UPDATE_LAST_LOGIN": False,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "VERIFYING_KEY": "",
    "AUDIENCE": None,
    "ISSUER": None,
    "JWK_URL": None,
    "LEEWAY": 0,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "USER_AUTHENTICATION_RULE": "easyjwt_auth.authentication.default_user_authentication_rule",
    "AUTH_TOKEN_CLASSES": ("easyjwt_auth.tokens.AccessToken",),
    "TOKEN_TYPE_CLAIM": "token_type",
    "TOKEN_USER_CLASS": "easyjwt_auth.models.TokenUser",
    "JTI_CLAIM": "jti",
    "CHECK_REVOKE_TOKEN": False,
    "REVOKE_TOKEN_CLAIM": "hash_password",
    "REMOTE_AUTH_SERVICE_URL": "http://remote-auth.test",
    "REMOTE_AUTH_SERVICE_TOKEN_PATH": "/auth/token/",
    "REMOTE_AUTH_SERVICE_REFRESH_PATH": "/auth/token/refresh/",
    "REMOTE_AUTH_SERVICE_VERIFY_PATH": "/auth/token/verify/",
    "REMOTE_AUTH_SERVICE_USER_PATH": "/auth/user/",
    "REMOTE_AUTH_SERVICE_PASSWORD_CHANGE_PATH": "/auth/password-change/",
    "REMOTE_AUTH_SERVICE_BLACKLIST_PATH": "/auth/token/blacklist/",
    "REMOTE_AUTH_REQUEST_TIMEOUT": 30,  # Timeout in seconds for HTTP requests
    "REMOTE_AUTH_SSL_VERIFY": True,  # Enable SSL certificate verification
    "USER_MODEL_SERIALIZER": "easyjwt_user.serializers.TokenUserSerializer",
    # Refresh-token cookie support — opt-in. Tests that exercise cookie mode
    # enable REFRESH_TOKEN_IN_COOKIE=True via monkeypatch on api_settings.
    "REFRESH_TOKEN_IN_COOKIE": False,
    "AUTH_COOKIE_NAME": "refresh_token",
    "AUTH_COOKIE_HTTP_ONLY": True,
    "AUTH_COOKIE_SECURE": False,
    "AUTH_COOKIE_SAMESITE": "Lax",
    "AUTH_COOKIE_DOMAIN": None,
    "AUTH_COOKIE_MAX_AGE": None,
    "ALLOWED_AUTH_ORIGINS": None,
    "BLACKLIST_ON_LOGOUT": True,
    # Social login — opt-in. Tests that exercise social login enable
    # SOCIAL_ENABLED=True via monkeypatch on api_settings, mirroring the
    # cookie-mode pattern above.
    "SOCIAL_ENABLED": False,
    "SOCIAL_PROVIDERS": ("google",),
    "SOCIAL_GOOGLE_CLIENT_ID": "test-google-client-id.apps.googleusercontent.com",
    "SOCIAL_LINK_POLICY": "create_or_link_by_email",
    "SOCIAL_ALLOW_SIGNUP": True,
    "SOCIAL_JWKS_TIMEOUT": 10,
    "SOCIAL_LEEWAY": 0,
    "SOCIAL_TOKEN_OBTAIN_SERIALIZER": "easyjwt_social.serializers.SocialTokenObtainSerializer",
    "REMOTE_AUTH_SERVICE_SOCIAL_PATH": "/auth/token/social/",
}

USE_TZ = True

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
