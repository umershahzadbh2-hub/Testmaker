from django.contrib.auth import get_user_model
from django.test import TestCase

from . import billing
from .models import Plan, School
from .views_api import make_token


class OwnerApiTests(TestCase):
    def test_owner_endpoints(self):
        admin = get_user_model().objects.create_user("boss", password="x-Str0ng-pass", is_staff=True)
        auth = {"HTTP_AUTHORIZATION": f"Bearer {make_token(admin)}"}
        school = School.objects.create(name="A")
        plan = Plan.objects.create(code="gold", name="Gold", price=500, period_days=10)
        billing.assign_plan(school, plan)
        for url in ("stats/", "schools/", "plans/", "ai/", "money/", "export/", "books/", "health/", f"schools/{school.pk}/users/"):
            self.assertEqual(self.client.get(f"/api/owner/{url}", **auth).status_code, 200, url)
        self.assertEqual(self.client.get("/api/owner/inactive/", **auth).status_code, 200)
        for block in (True, False):
            r = self.client.post(f"/api/owner/schools/{school.pk}/block/", {"block": block}, "application/json", **auth)
            self.assertEqual(r.json()["school"]["blocked"], block)
        due = self.client.get("/api/owner/money/", **auth).json()["expiring"][0]["id"]
        for action in ("remind", "renew"):
            r = self.client.post(f"/api/owner/subs/{due}/{action}/", {}, "application/json", **auth)
            self.assertEqual(r.status_code, 200, r.content)
