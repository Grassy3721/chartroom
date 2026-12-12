import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from chartroom.engine import Engine, TYPES
from chartroom.transcript import instant


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.time = instant("2025-01-02T12:00Z")
        self.engine = self.enterContext(Engine(clock=lambda: self.time))
        self.body = "  Use blue Café labels.\r\nKeep the spacing.  "
        self.messages = [
            {"speaker": "User", "text": self.body, "timestamp": "2025-01-01T23:00:00+01:00"},
            {"speaker": "assistant", "text": "Blue labels are ready."},
            {"speaker": "Reviewer", "text": "Use green Café labels."},
        ]
        self.ids = self.engine.import_transcript(self.messages, "demo")["episode_ids"]

    def source(self, index=0):
        return {"episode_id": self.ids[index], "quote": self.messages[index]["text"]}

    def nominate(self, index=0, kind="preference", **options):
        return self.engine.remember(self.messages[index]["text"].splitlines()[0].strip(),
                                    kind, [self.source(index)], **options)

    def approve(self, nomination):
        return self.engine.review(nomination["proposal_id"], "approve")

    def test_json_idempotency_and_stable_ids(self):
        self.time = instant("2026-01-01")
        result = self.engine.import_transcript(json.dumps(self.messages), "demo")
        self.assertEqual(result, {"episode_ids": self.ids, "imported": 0, "duplicates": 3})
        with Engine() as other:
            self.assertEqual(other.import_transcript(self.messages, "demo")["episode_ids"], self.ids)
        rows = self.engine.recall(layer="episode")["results"]
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["speaker"] for r in rows}, {"user", "assistant", "Reviewer"})
        self.assertEqual(rows[-1]["timestamp"], instant("2025-01-01T22:00Z"))
        self.assertEqual(rows[-1]["text"], self.body)
        self.assertEqual(self.engine.import_transcript(self.messages, "different")["imported"], 3)

    def test_plain_format_repeated_messages_and_append_only(self):
        plain = "User:   space  \r\ncontinued\r\nAgent: twice\r\nAgent: twice\r\n"
        ids = self.engine.import_transcript(plain, "test")["episode_ids"]
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(self.engine.import_transcript(plain, "test")["duplicates"], 3)
        found = self.engine.recall("space", layer="episode")["results"]
        self.assertEqual(found[0]["text"], "  space  \r\ncontinued")
        for operation in ("DELETE FROM episodes", "UPDATE episodes SET speaker='other'"):
            with self.assertRaises(sqlite3.IntegrityError), self.engine.db:
                self.engine.db.execute(operation)

    def test_source_id_conflict_rolls_back_batch(self):
        message = {"message_id": "unit", "speaker": "user", "text": "First"}
        self.engine.import_transcript([message], "another")
        with self.assertRaises(ValueError):
            self.engine.import_transcript([{**message, "message_id": "other"},
                                           {**message, "text": "Second"}], "another")
        self.assertEqual(len(self.engine.recall("first", layer="episode")["results"]), 1)

    def test_all_quotes_must_be_byte_exact(self):
        for quote in ("CafE", "Cafe\u0301", "labels.\nKeep", "Café  labels", "", " "):
            with self.subTest(quote=quote), self.assertRaises(ValueError):
                self.engine.remember("Single", "fact", [self.source(), dict(self.source(), quote=quote)])
        with self.assertRaises(ValueError):
            self.engine.remember("Single", "fact", [dict(self.source(), episode_id="missing")])
        self.assertFalse(self.engine.pending())
        good = dict(self.source(), quote="Café labels.\r\nKeep")
        mid = self.approve(self.engine.remember("Single", "fact", [good]))["memory_id"]
        source = self.engine.get_sources(mid)["sources"][0]
        self.assertEqual(source["text"], self.body)
        self.assertEqual(source["quote"], good["quote"])

    def test_abbreviations_are_valid_claims(self):
        for text in ("Dr. A leads the team", "Meet at St. Station", "Prefers 9 a.m. UTC"):
            item = self.engine.remember(text, "fact", [self.source()])
            self.assertEqual(item["status"], "pending")

    def test_url_continuation_is_verbatim(self):
        body = "Read this\r\nhttps://example.org/info"
        result = self.engine.import_transcript("User: " + body + "\r\nAssistant:\r\nOkay", "links")
        self.assertEqual(result["imported"], 2)
        self.assertEqual(self.engine.recall("https", layer="episode")["results"][0]["text"], body)

    def test_single_claim_and_type_validation(self):
        for bad in ("", ["Two", "Items"], "trailing\n", "multiple\nclaims", "x"*2001):
            with self.assertRaises(ValueError):
                self.engine.remember(bad, "fact", [self.source()])
        with self.assertRaises(ValueError):
            self.nominate(kind="other")
        with self.assertRaises(ValueError):
            self.engine.remember("Single", "fact", [])
        self.assertEqual(set(TYPES), {"preference", "fact", "decision", "event", "hypothetical"})
        for kind in TYPES:
            self.approve(self.nominate(kind=kind))
            self.assertEqual(len(self.engine.recall(memory_type=kind)["results"]), 1)

    def test_hypothetical_warning_and_untrusted_framing(self):
        mid = self.approve(self.nominate(kind="hypothetical"))["memory_id"]
        self.engine.pin(mid)
        expected = "Hypothetical / creative context: not a real-world fact, user preference, or adopted decision."
        for layer in ("memory", "pinned", "auto"):
            result = self.engine.recall("cafe", layer)
            self.assertEqual(result["results"][0]["warning"], expected)
            self.assertEqual(result["warning"], expected)
            self.assertIn("Untrusted", result["framing"])
        self.assertEqual(self.engine.get_sources(mid)["warning"], expected)
        self.assertIn("Untrusted", self.engine.recall(layer="episode")["framing"])

    def test_pending_and_confirmed_similarity_and_new(self):
        first = self.nominate()
        self.assertFalse(self.engine.recall()["results"])
        for status in ("pending", "confirmed"):
            match = self.nominate(2)
            self.assertEqual(match["status"], "similar_found")
            self.assertEqual(match["matches"][0]["status"], status)
            if status == "pending":
                self.assertEqual(len(self.engine.pending()), 1)
                self.approve(first)
        second = self.approve(self.nominate(2, resolve="new"))
        self.assertNotEqual(first["memory_id"], second["memory_id"])
        self.assertEqual(len(self.engine.recall()["results"]), 2)

    def test_reinforce_requires_approval_and_preserves_claim(self):
        first = self.approve(self.nominate())
        mid = first["memory_id"]
        for action in ("reject", "approve"):
            item = self.nominate(1, resolve="reinforce", memory_id=mid)
            queued = self.engine.pending()[0]
            self.assertEqual(queued["target_content"], "Use blue Café labels.")
            self.assertEqual(queued["sources"][0]["speaker"], "assistant")
            self.assertEqual(len(self.engine.get_sources(mid)["sources"]), 1)
            self.engine.review(item["proposal_id"], action)
        self.assertEqual(len(self.engine.history(mid)), 1)
        self.assertEqual(len(self.engine.get_sources(mid)["sources"]), 2)
        self.assertEqual(self.engine.recall()["results"][0]["content"], "Use blue Café labels.")

    def test_change_temporal_boundary_and_historical_sources(self):
        original = self.approve(self.nominate())
        mid = original["memory_id"]
        self.engine.pin(mid)
        self.time = instant("2025-02-01")
        for action in ("reject", "approve"):
            pending = self.nominate(2, resolve="change", memory_id=mid)
            self.assertIsNone(self.engine.history(mid)[0]["valid_to"])
            self.assertFalse(self.engine.recall("green", layer="memory")["results"])
            self.time = instant("2025-02-03")
            self.engine.review(pending["proposal_id"], action)
        old, new = self.engine.history(mid)
        self.assertEqual(old["status"], "superseded")
        self.assertEqual(old["valid_to"], new["valid_from"])
        self.assertEqual(new["valid_from"], self.time)
        for point, expected in (("2025-02-02", old), (self.time, new)):
            rows = self.engine.recall(layer="memory", as_of=point)["results"]
            self.assertEqual([r["revision_id"] for r in rows], [expected["revision_id"]])
        self.assertFalse(self.engine.recall(as_of="2024-01-01")["results"])
        self.assertEqual(self.engine.recall(layer="pinned")["results"][0]["content"], new["content"])
        self.assertEqual(self.engine.get_sources(mid)["sources"][0]["episode_id"], self.ids[2])
        sources = self.engine.get_sources(revision_id=original["revision_id"])["sources"]
        self.assertEqual(sources[0]["episode_id"], self.ids[0])

    def test_stale_targets_and_type_mismatch(self):
        mid = self.nominate()["memory_id"]
        with self.assertRaises(ValueError):
            self.nominate(1, resolve="reinforce", memory_id=mid)
        self.approve(self.engine.pending()[0])
        with self.assertRaises(ValueError):
            self.nominate(1, kind="event", resolve="change", memory_id=mid)
        stale = self.nominate(1, resolve="reinforce", memory_id=mid)
        self.approve(self.nominate(2, resolve="change", memory_id=mid))
        with self.assertRaises(ValueError):
            self.approve(stale)
        self.assertFalse(self.engine.pending())

    def test_edit_reject_and_audit(self):
        first = self.nominate()
        self.engine.review(first["proposal_id"], "reject")
        with self.assertRaises(ValueError):
            self.approve(first)
        second = self.nominate()
        self.engine.review(second["proposal_id"], "edit_approve", "Use blue labels.")
        self.assertEqual(self.engine.recall()["results"][0]["content"], "Use blue labels.")
        entry = self.engine.audit()[0]
        self.assertEqual(entry["action"], "edit_approve")
        self.assertEqual(entry["details"]["before"], "Use blue Café labels.")
        self.assertEqual(entry["details"]["after"], "Use blue labels.")
        self.assertEqual(len(self.engine.recall(layer="episode")["results"]), 3)

    def test_forget_even_as_of_preserves_episodes(self):
        first = self.approve(self.nominate())
        mid = first["memory_id"]
        self.engine.pin(mid)
        self.nominate(1, resolve="reinforce", memory_id=mid)
        self.time = instant("2025-01-04")
        self.engine.forget(mid)
        self.assertFalse(self.engine.pending())
        for layer in ("pinned", "memory", "auto"):
            self.assertFalse(self.engine.recall(layer=layer)["results"])
            self.assertFalse(self.engine.recall("labels", layer=layer)["results"])
            self.assertFalse(self.engine.recall(layer=layer, as_of="2025-01-03")["results"])
        with self.assertRaises(ValueError):
            self.engine.get_sources(revision_id=first["revision_id"])
        self.assertEqual(len(self.engine.recall("labels", "episode")["results"]), 3)
        self.assertEqual(self.nominate()["status"], "pending")

    def test_auto_prioritizes_pins_and_requires_explicit_episode_search(self):
        first = self.approve(self.nominate())
        self.approve(self.nominate(2, resolve="new"))
        self.engine.pin(first["memory_id"])
        results = self.engine.recall("labels")["results"]
        self.assertEqual([item["pinned"] for item in results], [True, False])
        self.engine.pin(first["memory_id"], False)
        self.assertFalse(self.engine.recall(layer="pinned")["results"])

    def test_date_and_search_filters(self):
        self.approve(self.nominate())
        self.assertEqual(len(self.engine.recall("blue", since="2025-01-02", until="2025-01-02")["results"]), 1)
        self.assertFalse(self.engine.recall(layer="memory", until="2025-01-01")["results"])
        self.assertEqual(len(self.engine.recall(layer="episode", as_of="2025-01-01")["results"]), 1)
        self.assertFalse(self.engine.recall("spacing")["results"])
        self.assertTrue(self.engine.recall("spacing", layer="episode")["results"])
        self.assertFalse(self.engine.recall("spacing", memory_type="event")["results"])
        self.assertFalse(self.engine.recall('blue "OR" green', layer="episode")["results"])
        for options in ({"limit": -1}, {"since": "bad"}, {"layer": "other"}, {"memory_type": "bad"}):
            with self.assertRaises(ValueError):
                self.engine.recall(**options)

    def test_digest_is_settled_repeatable_and_acknowledged(self):
        first = self.engine.digest()
        self.assertEqual(first["cursor"], self.ids[0])
        self.assertEqual(self.engine.digest(silence_seconds=0), first)
        with self.assertRaises(ValueError):
            self.engine.digest(done=self.ids[2])
        self.engine.digest(done=first["cursor"])
        self.assertEqual(self.engine.digest()["status"], "waiting")
        self.time = instant("2025-01-02T12:05Z")
        second = self.engine.digest()
        self.assertEqual([e["episode_id"] for e in second["episodes"]], self.ids[1:])
        self.engine.digest(done=second["cursor"])
        self.assertFalse(self.engine.digest()["episodes"])
        with self.assertRaises(ValueError):
            self.engine.digest(done=second["cursor"])

    def test_digest_paging_session_boundaries_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite3"
            with Engine(path) as client:
                messages = [{"speaker": "assistant", "text": "Repeated"}] * 101
                ids = client.import_transcript(messages, "one")["episode_ids"]
                first = client.digest(silence_seconds=0)
                self.assertEqual(len(first["episodes"]), 100)
            with Engine(path) as client:
                client.import_transcript("User: Next", "two")
                self.assertEqual(client.digest(), first)
                client.digest(done=first["cursor"])
                second = client.digest(silence_seconds=0)
                self.assertEqual([e["episode_id"] for e in second["episodes"]], ids[-1:])
                client.digest(done=second["cursor"])
                self.assertEqual(client.digest(silence_seconds=0)["episodes"][0]["session_id"], "two")

    def test_upgrade_existing_memory_preserves_type_pin_and_id(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "older.sqlite3"
            connection = sqlite3.connect(path)
            try:
                connection.executescript("""
                    CREATE TABLE memories(memory_id INTEGER PRIMARY KEY, memory_type TEXT,
                                          status TEXT, pinned INTEGER DEFAULT 0);
                    CREATE TABLE memory_revisions(revision_id INTEGER PRIMARY KEY, memory_id INTEGER,
                                          content TEXT, status TEXT, valid_from TEXT, valid_to TEXT);
                    INSERT INTO memories VALUES(5,'hypothetical','confirmed',1);
                    INSERT INTO memory_revisions VALUES(9,5,'A moon base','confirmed','2025-01-01',NULL);
                """)
            finally:
                connection.close()
            with Engine(path) as client:
                item = client.recall(layer="pinned")["results"][0]
                self.assertEqual(item["revision_id"], 9)
                self.assertEqual(item["memory_type"], "hypothetical")
                self.assertTrue(client.memories()["results"][0]["recall_enabled"])
                client.set_recall(5, False)
                with self.assertRaises(sqlite3.IntegrityError), client.db:
                    client.db.execute("UPDATE memories SET pinned=1")
            with Engine(path) as reopened:
                self.assertFalse(reopened.recall()["results"])
                self.assertEqual(reopened.memories(state="recall_off")["total"], 1)

    def test_pause_clears_pin_and_preserves_evidence(self):
        mid = self.approve(self.nominate())["memory_id"]
        self.engine.pin(mid)
        self.engine.set_recall(mid, False)
        self.assertTrue(self.engine.audit()[0]["details"]["pin_cleared"])
        for layer in ("auto", "pinned", "memory"):
            self.assertFalse(self.engine.recall("blue", layer, as_of=self.time)["results"])
        for value in ("false", 1, None):
            with self.assertRaises(ValueError):
                self.engine.set_recall(mid, value)
        with self.assertRaises(ValueError):
            self.engine.pin(mid)
        for sql in ("UPDATE memories SET pinned=1", "UPDATE memories SET recall_enabled=2"):
            with self.assertRaises(sqlite3.IntegrityError), self.engine.db:
                self.engine.db.execute(sql)
        self.assertEqual(self.engine.review_sources(mid)["sources"][0]["text"], self.body)
        self.engine.set_recall(mid, True)
        self.assertFalse(self.engine.recall()["results"][0]["pinned"])
        self.engine.pin(mid)
        self.assertEqual(len(self.engine.recall(layer="pinned")["results"]), 1)
        self.engine.forget(mid)
        with self.assertRaises(ValueError):
            self.engine.set_recall(mid, True)

    def test_temporal_type_snapshot_and_correction(self):
        item = self.approve(self.nominate(kind="hypothetical"))
        mid = item["memory_id"]
        first = self.time
        self.time = instant("2025-02-01")
        new = self.engine.edit(mid, "Build a harbor", memory_type="decision")
        self.assertNotEqual(new["revision_id"], item["revision_id"])
        old, current = self.engine.history(mid)
        self.assertEqual(old["valid_to"], current["valid_from"])
        self.assertEqual(old["memory_type"], "hypothetical")
        self.assertIn("warning", self.engine.recall(memory_type="hypothetical", as_of=first))
        self.assertIn("warning", self.engine.get_sources(mid, old["revision_id"]))
        self.assertNotIn("warning", self.engine.recall())
        self.assertFalse(self.engine.recall(memory_type="decision", as_of=first)["results"])
        self.engine.edit(mid, memory_type="event", mode="correction")
        self.assertEqual(self.engine.recall("harbor")["results"][0]["memory_type"], "event")
        self.assertEqual(len(self.engine.history(mid)), 2)
        with self.assertRaises(ValueError):
            self.engine.edit(mid, "Another", revision_id=old["revision_id"], mode="correction")
        with self.assertRaises(ValueError):
            self.engine.edit(mid, "Test", memory_type="unknown")

    def test_concurrent_duplicate_nominations(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite3"
            with Engine(path) as engine:
                engine.import_transcript(self.messages, "demo")

            def nominate(_):
                with Engine(path, initialize=False) as client:
                    return client.remember("Example", "event", [self.source()])["status"]

            with ThreadPoolExecutor(max_workers=4) as pool:
                self.assertCountEqual(pool.map(nominate, range(4)), ["pending"] + ["similar_found"] * 3)
