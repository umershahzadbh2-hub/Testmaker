from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("quiz", "0017_expiry_reminders")]
    operations = [migrations.AddField(
        model_name="school", name="blocked_users",
        field=models.JSONField(blank=True, editable=False, null=True))]
