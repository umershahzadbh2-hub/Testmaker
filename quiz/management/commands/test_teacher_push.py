"""Teacher app ki push ka test:  python manage.py test_teacher_push USERNAME [--title ..] [--body ..] [--token FCM_TOKEN]

--check: sirf secret/package ki jaanch (kuch bheje bina)."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from quiz import teacher_push


class Command(BaseCommand):
    help = "Teacher app ke phone par test push bhejta hai (FCM_SERVICE_ACCOUNT_JSON .env mein hona chahiye)."

    def add_arguments(self, parser):
        parser.add_argument("username", nargs="?", help="jis teacher ke phones par bhejna hai")
        parser.add_argument("--title", default="Test push")
        parser.add_argument("--body", default="Teacher app ki push theek kaam kar rahi hai.")
        parser.add_argument("--token", help="is user ke saved tokens ki jagah sirf yeh FCM token (save nahi hota)")
        parser.add_argument("--check", action="store_true", help="sirf configuration check karo")

    def handle(self, *args, **opts):
        if not teacher_push.is_configured():
            raise CommandError("FCM_SERVICE_ACCOUNT_JSON set nahi ya theek nahi. .env mein JSON file ka path likhein.")
        self.stdout.write(f"FCM project: {teacher_push.project_id()}")
        try:
            import google.oauth2.service_account  # noqa: F401
            import requests  # noqa: F401
        except ImportError:
            raise CommandError("google-auth ya requests install nahi: pip install -r requirements.txt")
        try:
            teacher_push._access_token()
            self.stdout.write(self.style.SUCCESS("Google se access token mil gaya: secret theek hai."))
        except Exception as e:
            raise CommandError(f"Google login nahi hua ({type(e).__name__}). Service-account file/JSON check karein.")
        if opts["check"]:
            return
        if not opts["username"]:
            raise CommandError("username dein (ya sirf jaanch ke liye --check).")
        user = get_user_model().objects.filter(username=opts["username"]).first()
        if user is None:
            raise CommandError(f"User '{opts['username']}' nahi mila.")
        if opts["token"]:
            tok = teacher_push.clean_token(opts["token"])
            if not tok:
                raise CommandError("Yeh FCM token theek nahi lagta.")
            tokens = [tok]
        else:
            tokens = list(user.push_tokens.values_list("token", flat=True))
            if not tokens:
                raise CommandError("Is user ka koi phone register nahi (app mein login kar ke push-token bhejein).")
        res = teacher_push._send_all(tokens, opts["title"], opts["body"], {"type": "test"})
        self.stdout.write(f"Bheji: {res['sent']}, kharab token hata diye: {res['removed']}, nakam: {res['failed']}")
        for e in res["errors"]:
            self.stdout.write(self.style.WARNING(f"  {e}"))
        if res["sent"] == 0:
            raise CommandError("Koi push nahi gayi.")
        self.stdout.write(self.style.SUCCESS("Phone par notification aani chahiye."))
