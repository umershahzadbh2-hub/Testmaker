from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('quiz', '0003_schoolprofile_paper_print_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='question',
            name='marking_scheme',
            field=models.TextField(blank=True, help_text="Har line me ek point aur uske marks, e.g. 'Definition - 1'", verbose_name='Marking scheme (short questions)'),
        ),
    ]
