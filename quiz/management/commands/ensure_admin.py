"""Server start par admin user khud bana do (GitHub Actions jaise khali database ke liye).

ADMIN_USERNAME aur ADMIN_PASSWORD environment mein hon to:
  - user na ho to bana deta hai (superuser + school admin)
  - user ho to uska password ADMIN_PASSWORD se mila deta hai (secret hi asal source hai)
Na hon to chup chap guzar jata hai. Password kabhi print nahi hota.
"""
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from quiz.access import ensure_profile
from quiz.models import Profile


class Command(BaseCommand):
    help = "ADMIN_USERNAME / ADMIN_PASSWORD se admin user banao ya password mila do."

    def handle(self, *args, **opts):
        username = (os.environ.get("ADMIN_USERNAME") or "").strip()
        password = os.environ.get("ADMIN_PASSWORD") or ""
        if not username or not password:
            self.stdout.write("ADMIN_USERNAME/ADMIN_PASSWORD set nahi - admin auto-create chhora.")
            return

        User = get_user_model()
        user, created = User.objects.get_or_create(username=username)
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()

        prof, _ = Profile.objects.get_or_create(user=user)
        school_name = (os.environ.get("ADMIN_SCHOOL_NAME") or "").strip()
        if school_name and not prof.institute_name and prof.school_id is None:
            prof.institute_name = school_name
            prof.save(update_fields=["institute_name"])
        prof = ensure_profile(user)
        if prof.role != Profile.ADMIN:
            prof.role = Profile.ADMIN
            prof.save(update_fields=["role"])
        if prof.must_change_password:
            prof.must_change_password = False
            prof.save(update_fields=["must_change_password"])

        self.stdout.write(f"Admin '{username}' {'ban gaya' if created else 'maujood tha, password mila diya'}.")
