from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("quiz", "0012_paper_templates")]
    operations = [
        migrations.AddField("school", "gemini_key_enc", models.TextField(blank=True, editable=False)),
    ]
