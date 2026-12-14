from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("quiz", "0013_school_gemini_key"),
    ]

    operations = [
        migrations.CreateModel(
            name="SchoolPreset",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=40)),
                ("n_mcq", models.PositiveSmallIntegerField(default=0)),
                ("marks_mcq", models.PositiveSmallIntegerField(default=1)),
                ("n_short", models.PositiveSmallIntegerField(default=0)),
                ("marks_short", models.PositiveSmallIntegerField(default=3)),
                ("n_long", models.PositiveSmallIntegerField(default=0)),
                ("marks_long", models.PositiveSmallIntegerField(default=5)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="presets", to="quiz.school")),
            ],
            options={
                "ordering": ["name", "pk"],
                "constraints": [models.UniqueConstraint(fields=("school", "name"), name="uniq_preset_name_per_school")],
            },
        ),
    ]
