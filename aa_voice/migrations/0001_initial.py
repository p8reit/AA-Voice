from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="VoiceResponse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("guild_id", models.PositiveBigIntegerField()),
                ("question_key", models.CharField(max_length=64)),
                ("question", models.CharField(max_length=180)),
                ("response", models.CharField(max_length=180)),
                ("response_key", models.CharField(max_length=64)),
                ("selections", models.PositiveBigIntegerField(default=0)),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("guild_id", "question_key", "response_key"), name="aa_voice_unique_response")]},
        )
    ]
