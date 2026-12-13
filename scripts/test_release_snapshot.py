"""Run with python scripts/test_release_snapshot.py; no network or build required."""

import unittest

from build_release import render_release_notes, verify_remis_snapshot


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.sha = "1" * 40
        self.sid = "a" * 64
        self.manifest = {"commit_sha": self.sha, "snapshot_id": self.sid}

    def test_generated_or_requested(self):
        for requested in (None, self.sid):
            verify_remis_snapshot(self.manifest, self.sha, requested)

    def test_exact_match_only(self):
        for requested in ("b" * 64, self.sid.upper(), self.sid + " ", ""):
            with self.subTest(requested=requested), self.assertRaises(SystemExit):
                verify_remis_snapshot(self.manifest, self.sha, requested)

    def test_invalid_manifest_or_commit(self):
        for value in (None, [], {}, {"snapshot_id": self.sid}, dict(self.manifest, commit_sha="0" * 40)):
            with self.subTest(value=value), self.assertRaises(SystemExit):
                verify_remis_snapshot(value, self.sha, None)

    def test_invalid_return_even_for_unpinned_exports(self):
        invalid = [{"commit_sha": self.sha}]
        invalid.extend(dict(self.manifest, snapshot_id=v) for v in (None, "", "  ", 123, True, [], {}))
        for value in invalid:
            for requested in (None, self.sid):
                with self.subTest(value=value, requested=requested), self.assertRaises(SystemExit):
                    verify_remis_snapshot(value, self.sha, requested)

    def test_release_note(self):
        notes = render_release_notes({
            "release_tag": "continuous-cn", "upstream_ref": "master", "upstream_sha": self.sha,
            "build_ref": "example", "build_sha": "2" * 40, "built_at_utc": "test", "artifacts": [],
            "remis_export": {"translated_entries": 1, "total_entries": 1, "coverage_pct": 100,
                             "tier_counts": {"current_exact": 1, "archive_exact": 0,
                                             "unique_source": 0, "fallback_english": 0}},
        })
        for key in ("commit_sha", "upstream_sha", "完整 SHA", "新目录"):
            self.assertIn(key, notes)
        self.assertNotIn("直接覆盖", notes)


if __name__ == "__main__":
    unittest.main()
