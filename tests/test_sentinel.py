import json
import os
import unittest
from unittest.mock import patch

from chartroom.engine import Engine, WARNING
from chartroom.sentinel import Sentinel, coverage, terms
from chartroom.transcript import instant


def chat(**data):
    return {"choices": [{"message": {"content": json.dumps(data)}}]}


class SentinelTests(unittest.TestCase):
    def setUp(self):
        self.at = instant("2025-01-01")
        self.engine = self.enterContext(Engine(clock=lambda: self.at))
        self.sentinel = Sentinel(self.engine)
        self.sentinel.configure(mode="live")
        self.source = self.engine.import_transcript("User: Example", "demo")["episode_ids"][0]

    def add(self, content, kind="fact"):
        item = self.engine.remember(content, kind, [{"episode_id": self.source, "quote": "Example"}],
                                    resolve="new")
        self.engine.review(item["proposal_id"], "approve")
        return item["memory_id"]

    def age(self):
        self.at = instant("2025-01-03")

    def test_idf_coverage_and_one_result(self):
        scores = coverage(["blue", "gold"], [{"blue"}, {"blue"}, {"gold"}])
        self.assertGreater(scores[2], scores[1])
        self.assertLess(scores[2], 1)
        self.add("Blue marker")
        self.add("Blue ink")
        target = self.add("Gold ink")
        self.age()
        self.sentinel.configure(score_threshold=0.25)
        result = self.sentinel.check("Remember blue gold?")
        self.assertEqual(result["injected"]["memory_id"], target)
        self.assertIn("Untrusted", result["injected"]["framing"])
        self.assertAlmostEqual(result["score"], scores[2])
        self.assertEqual(len(self.sentinel.log()[0]["candidates_json"]), 3)

    def test_local_cue_with_only_recent_context(self):
        self.add("Release labels")
        self.age()
        result = self.sentinel.check("What did we decide?", recent_turns=[{"content":"Release labels"}])
        self.assertEqual(result["decision"], "injected")
        self.assertEqual(self.sentinel.log()[0]["listen_output"]["thresholds"]["cooldown_hours"], 12)

    def test_contractions_do_not_dilute_coverage(self):
        self.assertEqual(terms("What's the weather?"), ["weather"])
        self.assertEqual(terms("I’m we’re I’ve I’ll I’d"), [])
        self.add("Weather briefing")
        self.age()
        result = self.sentinel.check("What's the weather?")
        self.assertEqual(result["score"], 1)
        self.assertEqual(self.sentinel.log()[0]["listen_output"]["terms"], ["weather"])

    def test_paused_memory_and_recent_corrections(self):
        mid = self.add("Copper labels")
        self.age()
        self.engine.set_recall(mid, False)
        self.assertIsNone(self.sentinel.check("Copper")["injected"])
        self.assertFalse(self.sentinel.log()[0]["candidates_json"])
        self.engine.set_recall(mid, True)
        self.assertEqual(self.sentinel.check("Copper", mode="shadow")["decision"], "shadow_match")
        self.engine.edit(mid, "Gold labels", mode="correction")
        self.assertIsNone(self.sentinel.check("Gold")["injected"])
        self.sentinel.configure(recent_hours=0)
        self.assertIsNone(self.sentinel.check("Copper")["injected"])
        self.assertEqual(self.sentinel.check("Gold")["decision"], "injected")

    def test_shadow_cooldown_live_and_expiry(self):
        self.add("Choose blue labels")
        self.age()
        for mode, decision in (("shadow", "shadow_match"), ("live", "injected"),
                               ("shadow", "cooldown_blocked"), ("live", "cooldown_blocked")):
            result = self.sentinel.check("Blue labels", mode=mode)
            self.assertEqual(result["decision"], decision)
            self.assertEqual(result["injected"] is None, decision != "injected")
        self.assertTrue(self.sentinel.log()[0]["candidates_json"][0]["cooldown"])
        self.at = instant("2025-01-03T12:00Z")
        self.assertEqual(self.sentinel.check("Blue labels")["decision"], "injected")
        self.assertEqual(len(self.sentinel.log()), 5)

    def test_ineligible_items_and_explicit_creative_context(self):
        first = self.add("Blue labels")
        self.engine.pin(first)
        self.engine.forget(self.add("Green labels"))
        self.add("Gold labels", "hypothetical")
        self.add("Red labels")
        self.engine.remember("Pending labels", "event", [{"episode_id": self.source, "quote": "Example"}])
        self.assertIsNone(self.sentinel.check("Red labels")["injected"])
        self.age()
        for query in ("blue labels", "green labels", "gold labels", "pending labels"):
            self.assertIsNone(self.sentinel.check(query)["injected"])
        result = self.sentinel.check("Hypothetical gold labels")
        self.assertEqual(result["injected"]["warning"], WARNING)
        self.assertEqual(self.sentinel.check("Red labels")["decision"], "injected")

    def test_reinforcement_and_revision_reset_recency(self):
        mid = self.add("Initial version")
        self.age()
        p = self.engine.remember("Initial version", "fact", [{"episode_id": self.source, "quote":"Exam"}],
                                 resolve="reinforce", memory_id=mid)
        self.engine.review(p["proposal_id"], "approve")
        self.assertIsNone(self.sentinel.check("Initial version")["injected"])
        self.engine.change(mid, "New version")
        self.assertIsNone(self.sentinel.check("New version")["injected"])
        self.sentinel.configure(recent_hours=0)
        self.assertIsNone(self.sentinel.check("Initial version")["injected"])
        self.assertEqual(self.sentinel.check("New version")["decision"], "injected")

    @patch("chartroom.sentinel.provider")
    def test_listen_resolves_context_and_cue_overrides_skip(self, provider):
        self.add("Copper valves")
        self.age()
        self.sentinel.configure(model="small", base_url="https://example.org/v1")
        provider.return_value = chat(should_search=False, keywords=["copper"], topic="valves")
        self.assertEqual(self.sentinel.check("Hello")["decision"], "skipped")
        turns = [{"role": "user", "content": "Materials?"}]
        result = self.sentinel.check("What did we decide about them?", recent_turns=turns)
        self.assertEqual(result["decision"], "injected")
        self.assertIn("Materials?", provider.call_args.args[2]["messages"][1]["content"])
        self.assertTrue(self.sentinel.log()[0]["listen_output"]["forced"])

    @patch("chartroom.sentinel.provider")
    def test_ladder_and_dates(self, provider):
        self.add("Copper valves")
        self.age()
        self.sentinel.configure(model="small", base_url="https://example.org/v1")
        for topic, stage in (("copper", "topic"), ("unmatched", "message")):
            provider.return_value = chat(should_search=True, keywords=["missing"], topic=topic,
                                         since="2025-01-01", until="2025-01-01")
            self.assertEqual(self.sentinel.check("valves", mode="shadow")["decision"], "shadow_match")
            self.assertEqual(self.sentinel.log()[0]["listen_output"]["stage"], stage)
        provider.return_value = chat(should_search=True, keywords=["copper"], until="2024-12-31")
        self.assertEqual(self.sentinel.check("Copper")["decision"], "withheld")

    @patch("chartroom.sentinel.request.build_opener")
    def test_timeout_uses_local_search_and_env_key_only(self, opener):
        self.add("Release labels")
        self.age()
        self.sentinel.configure(base_url="https://example.org/v1", model="test", embedding_model="embed")
        opener.return_value.open.side_effect = TimeoutError
        with patch.dict(os.environ, CHARTROOM_SENTINEL_API_KEY="test-key"):
            result = self.sentinel.check("Remember release labels?")
        self.assertEqual(result["decision"], "injected")
        self.assertEqual(opener.return_value.open.call_count, 2)
        for args, kwargs in opener.return_value.open.call_args_list:
            self.assertEqual(args[0].get_header("Authorization"), "Bearer test-key")
            self.assertLessEqual(kwargs["timeout"], 3)
        self.assertNotIn("test-key", json.dumps([self.sentinel.config(), self.sentinel.log()]))
        self.assertEqual(self.sentinel.log()[0]["listen_output"]["source"], "fallback")

    @patch("chartroom.sentinel.provider")
    def test_semantic_rescue_needs_z_score_and_lexical_floor(self, provider):
        self.add("Warehouse routing")
        for content in ("Green doors", "Copper wiring", "Window shades", "Blue labels"):
            self.add(content)
        self.age()
        self.sentinel.configure(base_url="https://example.org/v1", embedding_model="emb",
                                score_threshold=0.9, sem_floor=0.25, sem_z=1.5)
        vectors = [[1, 0], [1, 0]] + [[0, 1]] * 4
        provider.return_value = {"data": [{"embedding": v, "index": i} for i, v in enumerate(vectors)]}
        check = lambda: self.sentinel.check("Warehouse shipment", mode="shadow")["decision"]
        self.assertEqual(check(), "shadow_match")
        self.assertAlmostEqual(self.sentinel.log()[0]["candidates_json"][0]["sem_z"], 2)
        self.sentinel.configure(sem_floor=0.8)
        self.assertEqual(check(), "withheld")
        self.sentinel.configure(sem_floor=0.25, sem_z=3)
        self.assertEqual(check(), "withheld")
        provider.return_value = {"data": [{"embedding": [1, 0]}] * len(vectors)}
        self.assertEqual(check(), "withheld")

    @patch("chartroom.sentinel.provider")
    def test_recheck_after_network_before_injection(self, provider):
        mid = self.add("Blue labels")
        self.age()
        self.sentinel.configure(base_url="https://example.org/v1", embedding_model="test")

        def concurrent_update(*args):
            self.engine.pin(mid)
            raise TimeoutError

        provider.side_effect = concurrent_update
        self.assertIsNone(self.sentinel.check("Blue labels")["injected"])

    @patch("chartroom.sentinel.provider")
    def test_correction_during_scoring_invalidates_old_score(self, provider):
        mid = self.add("Copper labels")
        self.sentinel.configure(base_url="https://example.org/v1", embedding_model="test", recent_hours=0)

        def concurrent_edit(*args):
            self.engine.edit(mid, "Silver labels", mode="correction")
            raise TimeoutError

        provider.side_effect = concurrent_edit
        result = self.sentinel.check("Copper")
        self.assertEqual(result["decision"], "withheld")
        self.assertIsNone(result["injected"])

    def test_bad_configuration_is_atomic(self):
        for bad in ({"mode": "other"}, {"api_key": "example"}, {"cooldown_hours": -1},
                    {"base_url": "https://example.org/?key=value"}, {"score_threshold": 1.1}):
            with self.assertRaises(ValueError):
                self.sentinel.configure(**bad)
        self.assertEqual(self.sentinel.config()["mode"], "live")
