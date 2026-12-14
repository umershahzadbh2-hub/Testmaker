"""Plan expiry se REMINDER_DAYS (default 7) din pehle school admins ko yaad dehani (Step 21).

Roz chalayein (cron ya scripts/serve.sh). Dobara chalane par duplicate nahi jati.
Pehle dekhne ke liye: python manage.py send_expiry_reminders --dry-run
"""
from django.core.management.base import BaseCommand

from quiz import reminders


class Command(BaseCommand):
    help = "Plan khatam hone se pehle school admins ko in-app, email aur push se yaad dehani bhejo."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None,
                            help="kitne din pehle (default settings.REMINDER_DAYS)")
        parser.add_argument("--dry-run", action="store_true", help="sirf dikhao, kuch bhejo mat")

    def handle(self, *args, **opts):
        days = opts["days"] if opts["days"] is not None else reminders.reminder_days()
        res = reminders.run(days=days, dry_run=opts["dry_run"])
        tag = "[dry-run] " if opts["dry_run"] else ""
        for line in res["schools"]:
            self.stdout.write(f"{tag}{line}")
        self.stdout.write(f"{tag}{res['due']} school(s) ka plan {days} din ke andar khatam hota hai; "
                          f"{res['sent']} ko yaad dehani gayi ({res['email']} email, {res['push']} push).")
