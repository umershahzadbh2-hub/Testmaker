from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('quiz', '0010_aiusage'),
    ]

    operations = [
        migrations.AddField(
            model_name='subscription',
            name='amount_pkr',
            field=models.PositiveIntegerField(default=0, help_text='Is subscription par asal mein kitni rakam mili (trial = 0). Revenue isi se banta hai.', verbose_name='Wasool rakam (PKR)'),
        ),
    ]
