"""#8 Ek jaisi zaban: purane English alfaz web par wapas na aayein. Chalane ke liye: python manage.py test quiz.tests_glossary"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from quiz.templatetags.glossary import JOB_STATUS, job_status

BANNED = [
    "▶ Start<", ">Cancel<", "⏹ Cancel", "(Retry)", "pending)", "Delete book", "Edit paper",
    "+ Add question", "get_status_display", "Generation jobs", "AI Usage", ">Presets<", ">Templates<",
]


class GlossaryTests(SimpleTestCase):
    def test_job_status_labels(self):
        self.assertEqual(job_status("failed"), "Nakam")
        self.assertEqual(job_status("queued"), "Intizar mein")
        self.assertEqual(job_status("kuch aur"), "kuch aur")
        self.assertEqual(set(JOB_STATUS), {"queued", "running", "done", "failed", "cancelled"})

    def test_purane_alfaz_templates_mein_nahi(self):
        base = Path(settings.BASE_DIR) / "templates"
        bad = []
        for p in base.rglob("*.html"):
            text = p.read_text(encoding="utf-8")
            for w in BANNED:
                if w in text:
                    bad.append(f"{p.name}: {w}")
        self.assertEqual(bad, [], "GLOSSARY.md ke mutabiq badlein")
