"""Background worker (Celery) ke tests. Chalane ke liye: python manage.py test quiz.tests_celery

Asli Celery/Redis ki zaroorat nahi: quiz.tasks ko nakli module se badla jata hai aur run_generation mock hota hai."""
import sys
import types
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from . import services
from .models import Book, GenerationJob, Subject

QUEUE_ON = override_settings(USE_CELERY=True)


class CeleryBase(TestCase):
    def setUp(self):
        u = get_user_model().objects.create_user("ali", password="x")
        sub = Subject.objects.create(owner=u, name="Bio")
        self.book = Book.objects.create(owner=u, subject=sub, title="B", file="books/x.pdf", page_count=10)
        self.user = u
        self.task = mock.Mock()
        fake = types.ModuleType("quiz.tasks")
        fake.run_generation_task = self.task
        p = mock.patch.dict(sys.modules, {"quiz.tasks": fake})
        p.start()
        self.addCleanup(p.stop)

    def job(self, status=GenerationJob.QUEUED, **kw):
        return GenerationJob.objects.create(owner=self.user, book=self.book, status=status, **kw)

    def reload(self, job):
        job.refresh_from_db()
        return job


@QUEUE_ON
class EnqueueTests(CeleryBase):
    def test_start_job_puts_job_in_queue_not_thread(self):
        j = self.job()
        with mock.patch("quiz.services.threading.Thread") as th:
            self.assertTrue(services.start_job(j.pk))
        th.assert_not_called()
        self.task.apply_async.assert_called_once()
        self.assertEqual(self.task.apply_async.call_args.kwargs["args"], [j.pk])
        self.assertEqual(self.reload(j).status, GenerationJob.QUEUED)

    def test_retry_of_failed_job_resets_and_requeues(self):
        j = self.job(status=GenerationJob.FAILED, message="purana error", done_steps=3, total_steps=9,
                     finished=timezone.now())
        self.assertTrue(services.start_job(j.pk))
        j = self.reload(j)
        self.assertEqual((j.status, j.done_steps, j.total_steps), (GenerationJob.QUEUED, 0, 0))
        self.assertIsNone(j.finished)
        self.task.apply_async.assert_called_once()

    def test_running_or_done_job_is_not_queued(self):
        for st in (GenerationJob.RUNNING, GenerationJob.DONE):
            j = self.job(status=st)
            self.assertFalse(services.start_job(j.pk))
        self.task.apply_async.assert_not_called()

    def test_broker_down_fails_job_with_clear_message(self):
        self.task.apply_async.side_effect = ConnectionError("redis down")
        j = self.job()
        self.assertTrue(services.start_job(j.pk))
        j = self.reload(j)
        self.assertEqual(j.status, GenerationJob.FAILED)
        self.assertIn("Redis", j.message)
        self.assertNotIn("redis down", j.message)

    def test_sync_run_still_works_in_celery_mode(self):
        j = self.job()
        with mock.patch("quiz.services.run_generation") as rg:
            self.assertTrue(services.start_job(j.pk, run_async=False))
        rg.assert_called_once_with(j.pk)
        self.task.apply_async.assert_not_called()


class RunQueuedJobTests(CeleryBase):
    def test_worker_claims_queued_job_and_runs_it(self):
        j = self.job()
        with mock.patch("quiz.services.run_generation") as rg:
            self.assertTrue(services.run_queued_job(j.pk))
        rg.assert_called_once_with(j.pk)
        j = self.reload(j)
        self.assertEqual(j.status, GenerationJob.RUNNING)       # (run_generation mock hai, is liye RUNNING reh gayi)
        self.assertIsNotNone(j.started)

    def test_second_worker_for_same_job_does_nothing(self):
        j = self.job()
        with mock.patch("quiz.services.run_generation") as rg:
            self.assertTrue(services.run_queued_job(j.pk))
            self.assertFalse(services.run_queued_job(j.pk))
        rg.assert_called_once()

    def test_job_cancelled_while_waiting_is_never_run(self):
        j = self.job(status=GenerationJob.CANCELLED)
        with mock.patch("quiz.services.run_generation") as rg:
            self.assertFalse(services.run_queued_job(j.pk, redelivered=True))
        rg.assert_not_called()

    def test_redelivered_running_job_is_resumed(self):
        j = self.job(status=GenerationJob.RUNNING, started=timezone.now(), done_steps=4, total_steps=8)
        with mock.patch("quiz.services.run_generation") as rg:
            self.assertFalse(services.run_queued_job(j.pk))                  # normal delivery: chal rahi job nahi uthti
            self.assertTrue(services.run_queued_job(j.pk, redelivered=True)) # worker mar gaya tha: dobara uthao
        rg.assert_called_once_with(j.pk)
        self.assertEqual(self.reload(j).done_steps, 4)                       # progress zero nahi hui

    def test_cancel_requested_running_job_not_resumed(self):
        j = self.job(status=GenerationJob.RUNNING, started=timezone.now(), cancel_requested=True)
        with mock.patch("quiz.services.run_generation") as rg:
            self.assertFalse(services.run_queued_job(j.pk, redelivered=True))
        rg.assert_not_called()


class RefreshStateTests(CeleryBase):
    def running(self):
        return self.job(status=GenerationJob.RUNNING, started=timezone.now())

    def test_thread_mode_marks_orphan_running_job_failed(self):
        j = services.refresh_job_state(self.running())
        self.assertEqual(j.status, GenerationJob.FAILED)

    @QUEUE_ON
    def test_celery_mode_keeps_running_job_running(self):
        j = services.refresh_job_state(self.running())
        self.assertEqual(j.status, GenerationJob.RUNNING)

    @QUEUE_ON
    def test_celery_mode_still_times_out_stuck_job(self):
        j = self.job(status=GenerationJob.RUNNING,
                     started=timezone.now() - timezone.timedelta(minutes=500))
        self.assertEqual(services.refresh_job_state(j).status, GenerationJob.FAILED)


@QUEUE_ON
class RequeueCommandTests(CeleryBase):
    def run_cmd(self):
        from django.core.management import call_command
        call_command("requeue_jobs", stdout=mock.MagicMock())

    def test_orphan_running_failed_and_queued_requeued(self):
        running = self.job(status=GenerationJob.RUNNING, started=timezone.now())
        queued = self.job(status=GenerationJob.QUEUED)
        done = self.job(status=GenerationJob.DONE)
        self.run_cmd()
        self.assertEqual(self.reload(running).status, GenerationJob.FAILED)
        self.assertEqual(self.reload(queued).status, GenerationJob.QUEUED)
        self.assertEqual(self.reload(done).status, GenerationJob.DONE)
        self.task.apply_async.assert_called_once()
        self.assertEqual(self.task.apply_async.call_args.kwargs["args"], [queued.pk])

    @override_settings(USE_CELERY=False)
    def test_noop_when_celery_off(self):
        running = self.job(status=GenerationJob.RUNNING, started=timezone.now())
        self.run_cmd()
        self.assertEqual(self.reload(running).status, GenerationJob.RUNNING)
        self.task.apply_async.assert_not_called()
