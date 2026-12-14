import json
import urllib.error
import urllib.request

from django import forms
from django.contrib import admin, messages
from django.utils import timezone

from . import secrets_box

from .models import Subject, Question, Paper, Attempt, Answer, Book, Profile, Chapter, GenerationJob, School, Plan, Subscription, AIUsage, BookPage, Referral, Notification

for m in (Subject, Question, Paper, Attempt, Answer, Book, Profile, Chapter, GenerationJob, BookPage):
    admin.site.register(m)


class SchoolAdminForm(forms.ModelForm):
    """School ki maloomat + uski apni Gemini API key (encrypted save hoti hai, dobara screen par nahi aati)."""
    new_gemini_api_key = forms.CharField(
        label="Gemini API key (is school ki)", required=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password", "size": 50}),
        help_text="Nayi key likhein. Khali chhorein to maujooda key (ya global key) waisi hi rahegi.")
    clear_gemini_api_key = forms.BooleanField(
        label="Is school ki apni key hata do (global key use hogi)", required=False)

    class Meta:
        model = School
        fields = ["name", "address", "phone", "logo", "default_template"]

    def clean_new_gemini_api_key(self):
        key = (self.cleaned_data.get("new_gemini_api_key") or "").strip()
        if key and (len(key) < 20 or any(c.isspace() for c in key)):
            raise forms.ValidationError("Yeh Gemini API key nahi lagti (bohat chhoti hai ya space hai). Dobara copy karein.")
        return key

    def save(self, commit=True):
        school = super().save(commit=False)
        if self.cleaned_data.get("clear_gemini_api_key"):
            school.gemini_api_key = ""
        elif self.cleaned_data.get("new_gemini_api_key"):
            school.gemini_api_key = self.cleaned_data["new_gemini_api_key"]
        if commit:
            school.save()
            self._save_m2m()
        return school


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    form = SchoolAdminForm
    list_display = ("name", "phone", "referral_code", "has_own_key", "created")
    search_fields = ("name", "referral_code")
    readonly_fields = ("gemini_key_status", "referral_code")
    fields = ("name", "address", "phone", "logo", "default_template", "referral_code",
              "gemini_key_status", "new_gemini_api_key", "clear_gemini_api_key")
    actions = ["test_gemini_keys"]

    @admin.display(boolean=True, description="Apni Gemini key")
    def has_own_key(self, obj):
        return obj.has_own_gemini_key

    @admin.display(description="Maujooda Gemini key")
    def gemini_key_status(self, obj):
        if not obj or not obj.pk or not obj.has_own_gemini_key:
            return "Apni key nahi: global GEMINI_API_KEY use hoti hai."
        key = obj.gemini_api_key
        if not key:
            return "Key saved hai magar parhi nahi ja sakti (FIELD_ENCRYPTION_KEY/SECRET_KEY badli?). Nayi key likhein."
        return f"Apni key lagi hui hai: {secrets_box.mask(key)}"

    @admin.action(description="Chuni hui schools ki Gemini key test karo")
    def test_gemini_keys(self, request, queryset):
        for school in queryset:
            key = school.gemini_api_key
            if not key:
                self.message_user(request, f"{school.name}: apni key nahi (global key use hogi).", messages.WARNING)
                continue
            req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                         headers={"x-goog-api-key": key})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    json.loads(r.read())
                self.message_user(request, f"{school.name}: key theek hai.", messages.SUCCESS)
            except urllib.error.HTTPError as e:
                self.message_user(request, f"{school.name}: key qabool nahi hui (error {e.code}).", messages.ERROR)
            except Exception as e:
                self.message_user(request, f"{school.name}: test nahi ho saka ({type(e).__name__}).", messages.ERROR)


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
    readonly_fields = ("reminder_sent_for",)
    actions = ["mark_cancelled"]

    def save_model(self, request, obj, form, change):
        # naya (trial ke ilawa) subscription aur rakam khali: plan ki qeemat likh do, taake revenue mein ginti ho
        if not change and not obj.amount_pkr and obj.source != Subscription.SRC_TRIAL:
            obj.amount_pkr = obj.plan.price
        super().save_model(request, obj, form, change)

    @admin.action(description="Chuni hui subscriptions radd karo")
    def mark_cancelled(self, request, queryset):
        queryset.update(status=Subscription.CANCELLED, expires=timezone.now())


@admin.register(Referral)
class ReferralAdmin(admin.ModelAdmin):
    """Kis school ne kis ko bulaya, reward mila ya nahi. signup_ip se ek hi banday ke do school pakre ja sakte hain."""
    list_display = ("referrer", "referred", "status", "reward_days", "signup_ip", "created", "rewarded_at")
    list_filter = ("status",)
    search_fields = ("referrer__name", "referred__name", "code", "signup_ip")
    readonly_fields = ("created", "rewarded_at")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    """Schools ko gayi in-app yaad dehaniyan (sirf dekhne ke liye)."""
    list_display = ("school", "kind", "title", "created", "read_at")
    list_filter = ("kind",)
    search_fields = ("school__name", "title")

    def has_add_permission(self, request):
        return False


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
