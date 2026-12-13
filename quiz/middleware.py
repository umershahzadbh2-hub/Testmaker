"""Phase T15: teacher API ke bade JSON jawab halke (gzip). Sirf /api/teacher/ ka application/json.

PDF, kitab ki file (Range), tasveer aur HTML print page ko haath nahi lagaya jata, taake download/Range na tootay."""
from django.utils.cache import patch_vary_headers
from django.utils.text import compress_string

MIN_SIZE = 1024


class TeacherApiGzipMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resp = self.get_response(request)
        try:
            if not request.path.startswith("/api/teacher/"):
                return resp
            if getattr(resp, "streaming", False) or resp.has_header("Content-Encoding") or resp.status_code == 206:
                return resp
            if not (resp.get("Content-Type", "") or "").startswith("application/json"):
                return resp
            if "gzip" not in (request.META.get("HTTP_ACCEPT_ENCODING") or "").lower():
                return resp
            if len(resp.content) < MIN_SIZE:
                return resp
            data = compress_string(resp.content)
            if len(data) >= len(resp.content):
                return resp
            resp.content = data
            resp["Content-Encoding"] = "gzip"
            resp["Content-Length"] = str(len(data))
            patch_vary_headers(resp, ("Accept-Encoding",))
        except Exception:                                   # gzip ki wajah se jawab kabhi na ruke
            return resp
        return resp
