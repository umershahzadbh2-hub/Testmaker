# Background worker (Celery + Redis)

Default mein sab pehle jaisa chalta hai (thread). Worker on karne ke liye:

1. `pip install "celery[redis]>=5.3,<6.0"` aur Redis install/chalayein (`redis-server`)
2. `.env` mein likhein: `USE_CELERY=1` (zaroorat ho to `CELERY_BROKER_URL`, `CELERY_CONCURRENCY`)
3. Web server pehle ki tarah chalayein, aur alag terminal mein: `scripts/run_worker.sh`

Behavior:
- Job pehle QUEUED rehti hai, worker utha le to RUNNING. Cancel QUEUED job par bhi kaam karta hai.
- Worker beech mein mar jaye to job line mein wapas aati hai aur bane hue sawal chhor kar aage chalti hai.
- Redis band ho to job FAILED dikhti hai saaf message ke saath; Redis chalne par 'Dobara koshish'.
- Wapas thread par jaane ke liye `USE_CELERY=0`.

## GitHub Actions (run_server.yml)
- Workflow mein Redis service aur worker step pehle se jura hai; naya secret nahi chahiye
  (aap ke maujooda secrets hi istemal hote hain, code mein koi key nahi).
- Band karna ho: repo ke Settings > Secrets and variables > Actions > **Variables** mein `USE_CELERY` = `0`.
- Har run mein Redis naya hota hai, is liye shuru mein `python manage.py requeue_jobs` chalta hai:
  atki 'running' jobs failed ho jati hain ('Dobara koshish' se chalti hain), 'queued' jobs line mein wapas aati hain.
