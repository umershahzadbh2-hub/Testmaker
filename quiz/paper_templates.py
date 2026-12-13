"""Paper templates: tayyar (board/test style) aur school ke apne. Key: "simple" jaisi ya "c<id>"."""
FLAGS = ("show_student_box", "show_marks_table", "show_signatures")
TEXTS = ("heading", "mcq_title", "short_title", "long_title", "instructions")


def _t(name, **kw):
    return {"name": name, **{k: "" for k in TEXTS}, **{k: True for k in FLAGS}, **kw}


PRESETS = {
    "simple": _t("Simple (default)"),
    "punjab": _t("Punjab Board style", mcq_title="Objective Type", short_title="Subjective Part I (Short Questions)",
                 long_title="Subjective Part II (Long Questions)",
                 instructions="Overwriting or cutting in the objective part will get zero marks."),
    "federal": _t("Federal Board style", mcq_title="Multiple Choice Questions", short_title="Short Response Questions",
                  long_title="Extended Response Questions", instructions="Attempt all sections. Write neatly."),
    "classtest": _t("Class / Monthly test", show_marks_table=False, show_signatures=False),
}


def choices(school):
    own = [(f"c{t.pk}", t.name) for t in school.paper_templates.all()]
    return [(k, v["name"]) for k, v in PRESETS.items()] + own


def resolve(paper, school):
    """Paper ka template, warna school ka default, warna simple (delete hua custom bhi)."""
    for key in (paper.template_key, school.default_template):
        if key in PRESETS:
            return PRESETS[key]
        if key.startswith("c") and key[1:].isdigit():
            t = school.paper_templates.filter(pk=key[1:]).first()
            if t:
                return {k: getattr(t, k) for k in ("name",) + TEXTS + FLAGS}
    return PRESETS["simple"]
