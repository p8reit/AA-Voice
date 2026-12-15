from django.db import models


class VoiceResponse(models.Model):
    """Administrator-approved, guild-wide, non-sensitive reusable speech."""

    guild_id = models.PositiveBigIntegerField()
    question_key = models.CharField(max_length=64)
    question = models.CharField(max_length=180)
    response = models.CharField(max_length=180)
    response_key = models.CharField(max_length=64)
    selections = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("guild_id", "question_key", "response_key"),
                name="aa_voice_unique_response",
            )
        ]
