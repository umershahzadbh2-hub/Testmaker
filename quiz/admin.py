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
        label="Nayi Gemini keys (is school ki)", required=False,
        widget=forms.Textarea(attrs={"rows": 4, "cols": 60, "autocomplete": "off", "spellcheck": "false"}),
        help_text="Ek line mein ek key. Yeh maujooda keys ke saath jur jati hain.")
    remove_gemini_keys = forms.CharField(
        label="In number wali keys hatao", required=False, help_text="Misaal: 2 ya 1,3 (number upar likhe hain).")
    clear_gemini_api_key = forms.BooleanField(
        label="Is school ki sari keys hata do", required=False)

    class Meta:
        model = School
        fields = ["name", "address", "phone", "logo", "default_template"]

    def clean_new_gemini_api_key(self):
        keys = (self.cleaned_data.get("new_gemini_api_key") or "").split()
        if any(len(k) < 20 or len(k) > 200 for k in keys):
            raise forms.ValidationError("Koi Gemini API key theek nahi lagti (bohat chhoti ya lambi). Dobara copy karein.")
        return keys

    def clean_remove_gemini_keys(self):
        parts = (self.cleaned_data.get("remove_gemini_keys") or "").replace(",", " ").split()
        if not all(p.isdigit() and int(p) >= 1 for p in parts):
            raise forms.ValidationError("Sirf key ke number likhein, jaise 1,3.")
        return {int(p) for p in parts}

    def clean(self):
        data = super().clean()
        old = [] if data.get("clear_gemini_api_key") else self.instance.gemini_api_keys
        remove = data.get("remove_gemini_keys") or set()
        if remove and max(remove) > len(old):
            self.add_error("remove_gemini_keys", "Is number ki koi key nahi.")
        kept = [k for n, k in enumerate(old, 1) if n not in remove]
        keys = list(dict.fromkeys(kept + (data.get("new_gemini_api_key") or [])))
        if len(keys) > School.MAX_GEMINI_KEYS:
            self.add_error("new_gemini_api_key", f"Zyada se zyada {School.MAX_GEMINI_KEYS} keys.")
        data["gemini_keys_result"] = keys
        return data

    def save(self, commit=True):
        school = super().save(commit=False)
        d = self.cleaned_data
        if d.get("clear_gemini_api_key") or d.get("remove_gemini_keys") or d.get("new_gemini_api_key"):
            school.gemini_api_keys = d["gemini_keys_result"]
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
              "gemini_key_status", "new_gemini_api_key", "remove_gemini_keys",
              "clear_gemini_api_key")
    actions = ["test_gemini_keys"]

    @admin.display(boolean=True, description="Apni Gemini key")
    def has_own_key(self, obj):
        return obj.has_own_gemini_key

    @admin.display(description="Maujooda Gemini key")
    def gemini_key_status(self, obj):
        if not obj or not obj.pk or not obj.has_own_gemini_key:
            return "Apni key nahi: global GEMINI_API_KEY use hoti hai."
        keys = obj.gemini_api_keys
        if not keys:
            return "Key saved hai magar parhi nahi ja sakti (FIELD_ENCRYPTION_KEY/SECRET_KEY badli?). Nayi key likhein."
        return ", ".join(f"{n}) {secrets_box.mask(k)}" for n, k in enumerate(keys, 1))

    @admin.action(description="Chuni hui schools ki Gemini keys test karo")
    def test_gemini_keys(self, request, queryset):
        for school in queryset:
            keys = school.gemini_api_keys
            if not keys:
                self.message_user(request, f"{school.name}: apni key nahi (global key use hogi).", messages.WARNING)
                continue
            for n, key in enumerate(keys, 1):
                label = f"{school.name}, key {n}"
                req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
                                             headers={"x-goog-api-key": key})
                try:
                    with urllib.request.urlopen(req, timeout=20) as r:
                        json.loads(r.read())
                    self.message_user(request, f"{label}: theek hai.", messages.SUCCESS)
                except urllib.error.HTTPError as e:
                    self.message_user(request, f"{label}: qabool nahi hui (error {e.code}).", messages.ERROR)
                except Exception as e:
                    self.message_user(request, f"{label}: test nahi ho saka ({type(e).__name__}).", messages.ERROR)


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
