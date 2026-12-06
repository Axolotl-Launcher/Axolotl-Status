# Generated manually for GitHub OAuth account linking.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_auditlog"),
    ]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="github_id",
            field=models.BigIntegerField(blank=True, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="userprofile",
            name="github_login",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
    ]
