"""Paper ka common structure (HTML print aur PDF dono isi se banate hain): sections, numbering, marks, answer lines.
Is file mein Django ka koi import nahi, is liye alag se test ho sakti hai."""

SECTION_DEF = {
    "MCQ": ("A", "MCQs", "Choose the correct option."),
    "SHORT": ("B", "Short Questions", "Write short answers of the following questions."),
    "LONG": ("C", "Long Questions", "Answer the following questions in detail."),
}
ORDER = ("MCQ", "SHORT", "LONG")


def fmt(n):
    """5.0 -> '5', 2.5 -> '2.5'"""
    try:
        f = float(n)
    except (TypeError, ValueError):
        return str(n)
    return str(int(f)) if f.is_integer() else f"{f:g}"


def answer_lines(code, marks, short_per_mark=1, long_per_mark=2):
    """Jawab ke liye khali lines: short = marks ke hisaab se (kam az kam 2), long = takreeban 2 lines per mark."""
    if code == "MCQ":
        return 0
    if code == "LONG":
        return max(4, min(30, round(float(marks) * long_per_mark)))
    return max(2, min(12, round(float(marks) * short_per_mark)))


def build_sections(questions, short_per_mark=1, long_per_mark=2, titles=None):
    """questions: tarteeb se sawal (qtype, marks, text, options, correct, answer_note wale objects).
    Return: [{code, letter, title, qno, instruction, rule, count, marks, mixed, key_row, items:[...]}]
    Section ka Q number sirf maujood sections ko milta hai (Q.1, Q.2, ...)."""
    out = []
    for code in ORDER:
        qs = [q for q in questions if q.qtype == code]
        if not qs:
            continue
        letter, title, instr = SECTION_DEF[code]
        qno = len(out) + 1
        title = (titles or {}).get(code) or title
        marks = [q.marks for q in qs]
        total = sum(marks)
        mixed = len({float(m) for m in marks}) > 1
        # number sab ke barabar ho to '(10 x 1 = 10)', warna sirf section ka total
        rule = f"(Total: {fmt(total)} marks)" if mixed else f"({len(qs)} x {fmt(marks[0])} = {fmt(total)})"
        items = []
        for n, q in enumerate(qs, 1):
            lines = answer_lines(code, q.marks, short_per_mark, long_per_mark)
            items.append({
                "n": n, "text": q.text, "marks": fmt(q.marks), "options": list(q.options) if code == "MCQ" else [],
                "correct": q.correct, "answer": q.answer_note or "", "lines": lines, "line_range": list(range(lines))})
        out.append({
            "code": code, "letter": letter, "title": title, "qno": qno, "instruction": f"Q.{qno} {instr}",
            "rule": rule, "count": len(qs), "marks": total, "marks_str": fmt(total), "mixed": mixed, "items": items,
            "key_row": "  ".join(f"Q{it['n']}-{it['correct']}" for it in items) if code == "MCQ" else ""})
    return out


def totals(sections):
    return {"count": sum(s["count"] for s in sections), "marks": sum(s["marks"] for s in sections),
            "marks_str": fmt(sum(s["marks"] for s in sections))}
