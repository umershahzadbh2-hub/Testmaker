from django.contrib import admin
from .models import Subject, Question, Paper, Attempt, Answer, Book, Profile, Chapter, GenerationJob, School

for m in (Subject, Question, Paper, Attempt, Answer, Book, Profile, Chapter, GenerationJob, School):
    admin.site.register(m)
