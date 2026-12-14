"""Templates ke liye math/science filters (MATH_SYMBOLS.md). Asal kaam quiz/mathtext.py mein hai."""
from django import template
from django.utils.safestring import mark_safe

from .. import mathtext

register = template.Library()


@register.filter
def math(value):
    """Poora text: formulas/chemistry sahi shakal mein, baqi sab escape; naya line <br>. (linebreaksbr ki jagah)"""
    return mark_safe(mathtext.to_html("" if value is None else str(value)))


@register.filter
def mathplain(value):
    """Seedha text (Unicode sub/super): list mein |truncatechars se pehle lagayein, taake adhoora markup na dikhe."""
    return mathtext.to_plain("" if value is None else str(value))
