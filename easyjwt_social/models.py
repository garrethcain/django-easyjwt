from django.conf import settings
from django.db import models


class SocialAccount(models.Model):
    """A user identity held at an external provider (e.g. Google).

    `uid` stores the provider's stable subject identifier (the `sub` claim)
    rather than the email: providers can rotate or relay email addresses
    while the subject identifier is permanent, so it is the reliable key for
    recognizing a returning identity.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="social_accounts",
    )
    provider = models.CharField(max_length=30, db_index=True)
    uid = models.CharField(max_length=255)
    extra_data = models.JSONField(null=True, blank=True)
    creation_date = models.DateTimeField(auto_now_add=True)
    modified_date = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "social_account"
        constraints = [
            models.UniqueConstraint(fields=("provider", "uid"), name="unique_social_provider_uid"),
        ]

    def __str__(self):
        return f"{self.provider}:{self.uid}"
