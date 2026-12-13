import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


def seed_plans(apps, schema_editor):
    """Free, Basic aur Pro plan pehle se bana do (admin mein badle ja sakte hain)."""
    Plan = apps.get_model("quiz", "Plan")
    rows = [
        dict(code="free", name="Free", description="Shuruaat ke liye muft plan", price=0, period_days=30,
             jobs_per_day=None, questions_per_month=300, max_teachers=3, max_books=5, is_default=True, sort_order=1),
        dict(code="basic", name="Basic", description="Chhote school ke liye", price=1500, period_days=30,
             jobs_per_day=None, questions_per_month=2000, max_teachers=10, max_books=30, is_default=False, sort_order=2),
        dict(code="pro", name="Pro", description="Bara school: bila had", price=4000, period_days=30,
             jobs_per_day=0, questions_per_month=0, max_teachers=0, max_books=0, is_default=False, sort_order=3),
    ]
    for r in rows:
        Plan.objects.get_or_create(code=r["code"], defaults=r)


class Migration(migrations.Migration):

    dependencies = [
        ('quiz', '0008_profile_must_change_password_teacherpushtoken'),
    ]

    operations = [
        migrations.CreateModel(
            name='Plan',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.SlugField(max_length=30, unique=True)),
                ('name', models.CharField(max_length=60)),
                ('description', models.CharField(blank=True, max_length=200)),
                ('price', models.PositiveIntegerField(default=0, verbose_name='Qeemat (PKR)')),
                ('period_days', models.PositiveIntegerField(default=30, verbose_name='Muddat (din)')),
                ('jobs_per_day', models.PositiveIntegerField(blank=True, help_text='Khali = settings.MAX_JOBS_PER_DAY; 0 = bila had', null=True, verbose_name='Roz ki generation requests (har user)')),
                ('questions_per_month', models.PositiveIntegerField(default=0, help_text='0 = bila had', verbose_name='Mahine ke AI sawal (poore school ke)')),
                ('max_teachers', models.PositiveIntegerField(default=0, help_text='0 = bila had', verbose_name='Zyada se zyada teachers')),
                ('max_books', models.PositiveIntegerField(default=0, help_text='0 = bila had', verbose_name='Zyada se zyada books')),
                ('is_default', models.BooleanField(default=False, help_text='Jis school ki koi chalti subscription na ho use yeh plan milta hai', verbose_name='Free/default plan')),
                ('is_active', models.BooleanField(default=True, verbose_name='Dikhaya jaye')),
                ('sort_order', models.PositiveIntegerField(default=0)),
            ],
            options={
                'ordering': ['sort_order', 'price', 'id'],
            },
        ),
        migrations.CreateModel(
            name='Subscription',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(choices=[('active', 'Active'), ('expired', 'Expired'), ('cancelled', 'Cancelled')], default='active', max_length=10)),
                ('source', models.CharField(choices=[('admin', 'Admin ne lagaya'), ('payment', 'Payment'), ('trial', 'Trial')], default='admin', max_length=10)),
                ('starts', models.DateTimeField(default=django.utils.timezone.now)),
                ('expires', models.DateTimeField(blank=True, help_text='Khali = kabhi khatam nahi', null=True)),
                ('note', models.CharField(blank=True, max_length=200)),
                ('created', models.DateTimeField(auto_now_add=True)),
                ('plan', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='subscriptions', to='quiz.plan')),
                ('school', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='subscriptions', to='quiz.school')),
            ],
            options={
                'ordering': ['-starts', '-id'],
            },
        ),
        migrations.RunPython(seed_plans, migrations.RunPython.noop),
    ]
