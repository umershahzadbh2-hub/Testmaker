from django.db import migrations, models
import django.db.models.deletion
import quiz.models


class Migration(migrations.Migration):

    dependencies = [
        ("quiz", "0014_schoolpreset"),
    ]

    operations = [
        migrations.AddField(
            model_name="book",
            name="scope",
            field=models.CharField(choices=[("global", "Global library"), ("school", "School book"), ("personal", "My book")], db_index=True, default="school", max_length=10),
        ),
        migrations.AddField(
            model_name="book",
            name="class_name",
            field=models.CharField(blank=True, max_length=50, verbose_name="Class"),
        ),
        migrations.AddField(
            model_name="book",
            name="board",
            field=models.CharField(blank=True, max_length=80),
        ),
        migrations.AddField(
            model_name="book",
            name="subject_name",
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name="book",
            name="source",
            field=models.CharField(choices=[("pdf", "PDF"), ("scan", "Scan")], default="pdf", max_length=4),
        ),
        migrations.AddField(
            model_name="book",
            name="status",
            field=models.CharField(choices=[("draft", "Draft"), ("ready", "Ready")], default="ready", max_length=5),
        ),
        migrations.AlterField(
            model_name="book",
            name="subject",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="quiz.subject"),
        ),
        migrations.AlterField(
            model_name="book",
            name="file",
            field=models.FileField(blank=True, upload_to="books/"),
        ),
        migrations.CreateModel(
            name="BookPage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("number", models.PositiveIntegerField()),
                ("image", models.ImageField(upload_to=quiz.models.book_page_path)),
                ("width", models.PositiveIntegerField(default=0)),
                ("height", models.PositiveIntegerField(default=0)),
                ("size", models.PositiveIntegerField(default=0, verbose_name="Size (bytes)")),
                ("book", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="pages", to="quiz.book")),
            ],
            options={
                "ordering": ["number"],
                "constraints": [models.UniqueConstraint(fields=("book", "number"), name="uniq_page_number_per_book")],
            },
        ),
    ]
