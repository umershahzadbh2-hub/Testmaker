from django.contrib import admin
from django.urls import path, include
urlpatterns = [path("admin/", admin.site.urls), path("", include("quiz.urls"))]
# Note: /media/ public nahi hai. Books aur logos login-protected views se milti hain (quiz/urls.py).
