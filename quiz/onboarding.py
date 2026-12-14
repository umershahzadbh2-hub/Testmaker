"""Dashboard ka "Shuru karein" wizard: 5 qadam, har qadam par tick, aur agla qadam khud numayan.

Subjects, books aur chapters school mein shared hain (admin banata hai). Sawal aur papers ke qadam
user ke apne kaam se tick hote hain (teacher ke liye apne, admin ke liye school ke sab).
"""
from django.urls import reverse

from . import access


def steps(user):
    """[{key, title, hint, url, label, done, current, locked}] ... current = pehla adhoora qadam."""
    admin = access.is_school_admin(user)
    n_subjects = access.subjects_for(user).count()
    books = access.books_for(user)
    first_book = books.order_by("-uploaded").first()
    n_books = books.count()
    n_chapters = access.chapters_for(user).count()
    n_questions = access.editable_questions(user).count()
    n_papers = access.papers_for(user).count()

    book_url = reverse("book_detail", args=[first_book.pk]) if first_book else reverse("book_list")
    chapters_url = reverse("book_chapters", args=[first_book.pk]) if first_book else reverse("book_list")
    admin_note = "" if admin else " (school admin ka kaam)"

    raw = [
        ("subject", "Subject banayein", "Jaise English, Urdu, Science." + admin_note,
         reverse("subjects"), "Subject banayein", n_subjects > 0, False),
        ("book", "Kitab ka PDF upload karein", "Kitab kis subject ki hai, wo chunein, phir PDF dein." + admin_note,
         reverse("book_list"), "Kitab upload karein", n_books > 0, n_subjects == 0),
        ("chapters", "Chapters theek karein", "Auto-detect dabayein, phir dekh lein ke pages sahi hain." + admin_note,
         chapters_url, "Chapters kholein", n_chapters > 0, n_books == 0),
        ("questions", "Sawal banwayein", "MCQ, Short, Long ki tadad likhein. AI sawal banata hai, aap manzoor karte hain.",
         book_url, "Sawal banayein", n_questions > 0, n_books == 0 or n_chapters == 0),
        ("paper", "Paper banayein aur print karein", "Manzoor sawalon se paper, phir print ya PDF.",
         reverse("paper_create"), "Paper banayein", n_papers > 0, n_questions == 0),
    ]
    out, current_set = [], False
    for key, title, hint, url, label, done, locked in raw:
        current = (not done) and (not current_set) and not locked
        if not done and not current_set:
            current_set = True
        out.append({"key": key, "title": title, "hint": hint, "url": url, "label": label,
                    "done": done, "current": current, "locked": locked and not done})
    return out


def summary(user):
    s = steps(user)
    done = sum(1 for x in s if x["done"])
    return {"steps": s, "done": done, "total": len(s), "complete": done == len(s)}
