"""Web ke templates ke liye ek jaisi zaban (GLOSSARY.md dekhein). Model ke labels nahi badalte, is liye migration nahi banti."""
from django import template

register = template.Library()

# GenerationJob.status -> Roman Urdu
JOB_STATUS = {
    "queued": "Intizar mein",
    "running": "Chal rahi hai",
    "done": "Mukammal",
    "failed": "Nakam",
    "cancelled": "Radd",
}


@register.filter
def job_status(value):
    return JOB_STATUS.get(value, value)
