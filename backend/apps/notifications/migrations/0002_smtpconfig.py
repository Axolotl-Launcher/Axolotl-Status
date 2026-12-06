# Generated manually for SMTPConfig singleton model.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="channel",
            name="target",
            field=models.CharField(max_length=2000),
        ),
        migrations.CreateModel(
            name="SMTPConfig",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("enabled", models.BooleanField(default=False)),
                ("host", models.CharField(blank=True, default="", max_length=255)),
                ("port", models.PositiveIntegerField(default=587)),
                ("username", models.CharField(blank=True, default="", max_length=255)),
                ("password_ciphertext", models.TextField(blank=True, default="")),
                (
                    "security",
                    models.CharField(
                        choices=[
                            ("starttls", "STARTTLS"),
                            ("ssl", "SSL/TLS"),
                            ("none", "None"),
                        ],
                        default="starttls",
                        max_length=16,
                    ),
                ),
                ("from_email", models.CharField(blank=True, default="", max_length=255)),
                ("timeout", models.PositiveIntegerField(default=10)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "db_table": "notifications_smtp_config",
            },
        ),
    ]
