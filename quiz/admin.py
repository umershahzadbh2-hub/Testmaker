from django.contrib import admin
from django.utils import timezone

from .models import Subject, Question, Paper, Attempt, Answer, Book, Profile, Chapter, GenerationJob, School, Plan, Subscription, AIUsage

for m in (Subject, Question, Paper, Attempt, Answer, Book, Profile, Chapter, GenerationJob, School):
    admin.site.register(m)


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "price", "period_days", "jobs_per_day", "questions_per_month",
                    "max_teachers", "max_books", "is_default", "is_active", "sort_order")
    list_editable = ("price", "is_active", "sort_order")
    prepopulated_fields = {"code": ("name",)}


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("school", "plan", "status", "source", "amount_pkr", "starts", "expires")
    list_filter = ("status", "plan", "source")
    search_fields = ("school__name", "note")
    autocomplete_fields = ()
    actions = ["mark_cancelled"]

    def save_model(self, request, obj, form, change):
        # naya (trial ke ilawa) subscription aur rakam khali: plan ki qeemat likh do, taake revenue mein ginti ho
        if not change and not obj.amount_pkr and obj.source != Subscription.SRC_TRIAL:
            obj.amount_pkr = obj.plan.price
        super().save_model(request, obj, form, change)

    @admin.action(description="Chuni hui subscriptions radd karo")
    def mark_cancelled(self, request, queryset):
        queryset.update(status=Subscription.CANCELLED, expires=timezone.now())


@admin.register(AIUsage)
class AIUsageAdmin(admin.ModelAdmin):
    """Sirf dekhne ke liye: hisaab haath se badalna nahi chahiye."""
    list_display = ("created", "school", "user", "kind", "provider", "model", "input_tokens", "output_tokens", "cost_usd")
    list_filter = ("provider", "kind", "school")
    date_hierarchy = "created"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
