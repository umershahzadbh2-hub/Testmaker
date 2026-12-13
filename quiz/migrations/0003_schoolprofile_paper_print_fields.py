import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('quiz', '0002_question_approved_question_source_pages_book_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SchoolProfile',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=200, verbose_name='School name')),
                ('address', models.CharField(blank=True, max_length=200, verbose_name='Address / tagline')),
                ('logo', models.FileField(blank=True, upload_to='logos/')),
                ('owner', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='school', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddField(
            model_name='paper',
            name='class_name',
            field=models.CharField(blank=True, max_length=60, verbose_name='Class'),
        ),
        migrations.AddField(
            model_name='paper',
            name='exam_date',
            field=models.DateField(blank=True, null=True, verbose_name='Exam date'),
        ),
        migrations.AddField(
            model_name='paper',
            name='exam_time',
            field=models.TimeField(blank=True, null=True, verbose_name='Exam start time'),
        ),
    ]
