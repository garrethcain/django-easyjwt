from django.urls import path

from .views import SocialTokenObtainView

urlpatterns = [
    path("token/social/", SocialTokenObtainView.as_view(), name="token_obtain_social"),
]
