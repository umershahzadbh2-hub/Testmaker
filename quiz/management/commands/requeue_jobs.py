"""Server (re)start par chalao (USE_CELERY=1 ho tab): Redis khali ho chuka hota hai, is liye
- jo jobs 'running' thi lekin ab koi worker nahi chala raha, unhein failed mark karta hai ('Dobara koshish' se chalti hain)
- jo jobs 'queued' thi, unhein line mein dobara daalta hai.
USE_CELERY=0 ho to kuch nahi karta."""
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from quiz import services
from quiz.models import GenerationJob


class Command(BaseCommand):
    help = "Celery mode: restart ke baad atki hui jobs ko theek karo."

    def handle(self, *args, **opts):
        if not getattr(settings, "USE_CELERY", False):
            self.stdout.write("USE_CELERY band hai - kuch karne ki zaroorat nahi.")
            return
        failed = GenerationJob.objects.filter(status=GenerationJob.RUNNING).update(
            status=GenerationJob.FAILED, finished=timezone.now(), cancel_requested=True,
            message="Server dobara chalne ki wajah se kaam beech mein ruk gaya. "
                    "Jo sawal ban chuke hain woh mehfooz hain. 'Dobara koshish' dabayein.")
        queued = list(GenerationJob.objects.filter(status=GenerationJob.QUEUED).values_list("pk", flat=True))
        for pk in queued:
            services.start_job(pk)
        self.stdout.write(f"{failed} atki job failed mark ki, {len(queued)} job dobara line mein daali.")
