from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("quiz", "0011_subscription_amount_pkr")]
    operations = [
        migrations.AddField("school", "default_template", models.CharField(blank=True, max_length=20)),
        migrations.AddField("paper", "template_key", models.CharField(blank=True, max_length=20)),
        migrations.CreateModel(
            name="PaperTemplate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=80, verbose_name="Template ka naam")),
                ("heading", models.CharField(blank=True, max_length=150, verbose_name="Header line (board / session)")),
                ("mcq_title", models.CharField(blank=True, max_length=60, verbose_name="MCQ section ka naam")),
                ("short_title", models.CharField(blank=True, max_length=60, verbose_name="Short section ka naam")),
                ("long_title", models.CharField(blank=True, max_length=60, verbose_name="Long section ka naam")),
                ("instructions", models.TextField(blank=True, verbose_name="Default instructions")),
                ("show_student_box", models.BooleanField(default=True, verbose_name="Name / Roll No")),
                ("show_marks_table", models.BooleanField(default=True, verbose_name="Marks table")),
                ("show_signatures", models.BooleanField(default=True, verbose_name="Signatures")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name="paper_templates", to="quiz.school")),
            ],
            options={"ordering": ["name", "id"]},
        ),
    ]
