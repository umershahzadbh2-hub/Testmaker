from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("quiz", "0015_book_library_and_pages"),
    ]

    operations = [
        migrations.AddField(
            model_name="school",
            name="referral_code",
            field=models.CharField(blank=True, editable=False, max_length=12, null=True, unique=True),
        ),
        migrations.AlterField(
            model_name="subscription",
            name="source",
            field=models.CharField(choices=[("admin", "Admin ne lagaya"), ("payment", "Payment"), ("trial", "Trial"), ("referral", "Referral reward")], default="admin", max_length=10),
        ),
        migrations.CreateModel(
            name="Referral",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=12)),
                ("status", models.CharField(choices=[("pending", "Payment ka intezar"), ("rewarded", "Reward mil gaya"), ("skipped", "Reward nahi diya gaya")], db_index=True, default="pending", max_length=10)),
                ("reward_days", models.PositiveIntegerField(default=0)),
                ("note", models.CharField(blank=True, max_length=200)),
                ("signup_ip", models.GenericIPAddressField(blank=True, null=True)),
                ("created", models.DateTimeField(auto_now_add=True)),
                ("rewarded_at", models.DateTimeField(blank=True, null=True)),
                ("referred", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="referral_received", to="quiz.school")),
                ("referrer", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="referrals_made", to="quiz.school")),
            ],
            options={"ordering": ["-created", "-id"]},
        ),
    ]
