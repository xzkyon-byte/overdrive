import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from overdrive import errors, meta
from overdrive.client import GraphAPIError
from overdrive.config import load_settings
from overdrive.form import form_to_task
from overdrive.jobs import INTERRUPTED_REMARK, JobManager
from overdrive.queue import build_plan
from overdrive.storage import JobStore
from tests.test_form import sample_form


class MetaAlignmentTests(unittest.TestCase):
    def test_counts_match_report(self):
        self.assertEqual(len(meta.COUNTRIES), 99)
        total_positions = sum(len(v) for v in meta.POSITIONS.values())
        self.assertEqual(total_positions, 22)
        self.assertEqual({k: len(v) for k, v in meta.POSITIONS.items()},
                         {"facebook": 10, "instagram": 8, "audience_network": 2,
                          "messenger": 1, "threads": 1})
        self.assertEqual(len(meta.CALL_TO_ACTIONS), 19)
        self.assertEqual(len(meta.CONVERSION_EVENTS), 8)
        self.assertEqual(len(meta.PUBLISHER_PLATFORMS), 5)

    def test_country_labels_and_codes(self):
        countries = dict(meta.COUNTRIES)
        self.assertEqual(countries["CN"], "中国")
        self.assertEqual(countries["HK"], "中国香港")
        self.assertEqual(countries["MO"], "中国澳门")
        self.assertEqual(countries["TW"], "中国台湾")
        self.assertEqual(countries["BN"], "文莱")
        self.assertEqual(countries["PR"], "波多黎各")
        self.assertEqual(len(set(countries)), 99)

    def test_position_values(self):
        fb = [p["value"] for p in meta.POSITIONS["facebook"]]
        ig = [p["value"] for p in meta.POSITIONS["instagram"]]
        self.assertIn("facebook_reels_overlay", fb)
        self.assertIn("instream_video", fb)
        self.assertIn("profile_reels", ig)
        self.assertIn("ig_search", ig)
        self.assertEqual(meta.POSITIONS["audience_network"][0]["value"], "classic")
        self.assertEqual(meta.POSITIONS["messenger"][0]["value"], "story")
        self.assertEqual(meta.POSITIONS["threads"][0]["value"], "threads_stream")

    def test_cta_and_event_values(self):
        ctas = [c["value"] for c in meta.CALL_TO_ACTIONS]
        self.assertEqual(ctas[0], "NO_BUTTON")
        for value in ("APPLY_NOW", "BOOK_NOW", "GET_SHOWTIMES", "ORDER_NOW", "WATCH_MORE", "LEARN_MORE"):
            self.assertIn(value, ctas)
        for legacy in ("BOOK_TRAVEL", "CALL_NOW", "CANCEL"):
            self.assertNotIn(legacy, ctas)
        events = [e["value"] for e in meta.CONVERSION_EVENTS]
        self.assertIn("INITIATED_CHECKOUT", events)
        self.assertIn("CONTENT_VIEW", events)
        self.assertIn("SUBSCRIBE", events)
        self.assertNotIn("INITIATE_CHECKOUT", events)


class CreativeAndDefaultTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings(ROOT / "config.example.json")

    def _plan(self, **overrides):
        return build_plan(self.settings, {"tasks": [form_to_task(sample_form(**overrides))]})

    def test_no_button_omits_call_to_action(self):
        form = sample_form(series_count=1, adset_count=1, creatives=[{
            "type": "image", "path": "C:/tmp/a.png", "message": "hi",
            "link": "https://example.com", "call_to_action": "NO_BUTTON",
        }])
        plan = build_plan(self.settings, {"tasks": [form_to_task(form)]})[0]
        link_data = plan.units[0].creative["object_story_spec"]["link_data"]
        self.assertNotIn("call_to_action", link_data)

    def test_get_showtimes_cta_used(self):
        form = sample_form(series_count=1, adset_count=1, creatives=[{
            "type": "video", "path": "C:/tmp/a.mp4", "link": "https://example.com/v",
            "call_to_action": "GET_SHOWTIMES", "display_link": "example.com",
        }])
        plan = build_plan(self.settings, {"tasks": [form_to_task(form)]})[0]
        cta = plan.units[0].creative["object_story_spec"]["video_data"]["call_to_action"]
        self.assertEqual(cta["type"], "GET_SHOWTIMES")
        self.assertEqual(cta["value"]["link"], "https://example.com/v")

    def test_default_adset_count_is_five(self):
        form = sample_form()
        form.pop("adset_count")
        task = form_to_task(form)
        self.assertEqual(task["adset_count"], 5)

    def test_default_result_when_no_positions_still_builds(self):
        form = sample_form(series_count=1, adset_count=1)
        form["targeting"].pop("positions")
        form["targeting"].pop("excluded_positions")
        plan = build_plan(self.settings, {"tasks": [form_to_task(form)]})[0]
        self.assertEqual(plan.units[0].adset["targeting"]["geo_locations"]["countries"], ["US", "JP"])


class ErrorClassificationTests(unittest.TestCase):
    def test_known_codes(self):
        self.assertEqual(errors.classify(190).error_class, errors.AUTH)
        self.assertEqual(errors.classify(190, subcode=463).title, "访问令牌已过期")
        self.assertEqual(errors.classify(10).error_class, errors.PERMISSION)
        r = errors.classify(17)
        self.assertEqual(r.error_class, errors.RATE_LIMIT)
        self.assertTrue(r.retryable)
        self.assertEqual(errors.classify(100).error_class, errors.VALIDATION)
        self.assertEqual(errors.classify(368).error_class, errors.POLICY_REJECTED)

    def test_message_fallbacks(self):
        self.assertEqual(errors.classify(None, "Application request limit reached").error_class, errors.RATE_LIMIT)
        self.assertEqual(errors.classify(None, "Ad not approved by policy").error_class, errors.POLICY_REJECTED)
        self.assertEqual(errors.classify(None, "Session has expired").error_class, errors.AUTH)
        self.assertEqual(errors.classify(None, "something odd").error_class, errors.UNKNOWN)

    def test_graph_error_formatting(self):
        exc = GraphAPIError("Invalid OAuth access token", code=190, subcode=463)
        self.assertEqual(exc.error_class, errors.AUTH)
        self.assertIn("[AUTH]", str(exc))
        self.assertIn("建议", str(exc))
        self.assertEqual(exc.raw_message, "Invalid OAuth access token")


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "jobs.db"
        self.settings = load_settings(ROOT / "config.example.json")
        self.stores = []

    def _store(self):
        store = JobStore(self.db)
        self.stores.append(store)
        return store

    def tearDown(self):
        import gc
        for store in self.stores:
            try:
                store.close()
            except Exception:
                pass
        gc.collect()
        try:
            self.tmp.cleanup()
        except PermissionError:
            pass

    def _wait(self, manager, job_id, timeout=5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            job = manager.get(job_id)
            if job and job["status"] in ("success", "failed"):
                return job
            time.sleep(0.02)
        self.fail("job did not finish in time")

    def test_jobs_survive_restart(self):
        store = self._store()
        first = JobManager(store)
        doc = {"tasks": [form_to_task(sample_form(series_count=1, adset_count=1))]}
        started = first.start(self.settings, doc, live=False)
        done = self._wait(first, started["id"])
        self.assertEqual(done["status"], "success")

        reloaded = JobManager(self._store())
        jobs = reloaded.list(brief=False)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["id"], done["id"])
        self.assertEqual(jobs[0]["status"], "success")
        self.assertEqual(jobs[0]["success"], 3)
        self.assertEqual(len(jobs[0]["steps"]), len(done["steps"]))
        self.assertTrue(jobs[0]["finished_at"])

        nxt = reloaded.start(self.settings, doc, live=False)
        self.assertEqual(nxt["id"], done["id"] + 1)
        self._wait(reloaded, nxt["id"])

    def test_clear_deletes_persisted_rows(self):
        manager = JobManager(self._store())
        doc = {"tasks": [form_to_task(sample_form(series_count=1, adset_count=1))]}
        job = manager.start(self.settings, doc, live=False)
        self._wait(manager, job["id"])
        self.assertEqual(manager.clear(), 1)
        again = JobManager(self._store())
        self.assertEqual(again.list(), [])

    def test_interrupted_job_marked_failed_on_reload(self):
        store = self._store()
        iso = "2026-12-16 23:00:00"
        store.save({
            "id": 7, "name": "被中断的任务", "task_names": ["x"], "mode": "dry-run",
            "status": "publishing", "progress": 30, "total": 4, "success": 1, "failed": 0,
            "created_at": iso, "started_at": iso, "finished_at": None, "remark": "",
            "ledger": None, "live": False, "results": [], "steps": [],
        })
        manager = JobManager(self._store())
        job = manager.get(7)
        self.assertEqual(job["status"], "failed")
        self.assertIn(INTERRUPTED_REMARK, job["remark"])
        self.assertTrue(job["finished_at"])


if __name__ == "__main__":
    unittest.main()
