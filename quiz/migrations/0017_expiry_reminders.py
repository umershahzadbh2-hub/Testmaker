from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("quiz", "0016_referral"),
    ]

    operations = [
        migrations.AddField(
            model_name="subscription",
            name="reminder_sent_for",
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.CreateModel(
            name="Notification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(db_index=True, default="plan_expiry", max_length=20)),
                ("title", models.CharField(max_length=120)),
                ("body", models.CharField(blank=True, max_length=300)),
                ("url", models.CharField(blank=True, max_length=200)),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="notifications", to="quiz.school")),
            ],
            options={"ordering": ["-created", "-id"]},
        ),
    ]
