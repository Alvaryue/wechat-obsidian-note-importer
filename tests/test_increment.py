import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from wetrace_to_unified import convert_wetrace_json
from make_obsidian_pack import select_records


class IncrementTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.item = {"time": "2026-07-01 07:00:00", "sender": "me", "content": "A"}

    def rows(self, *items):
        path = self.root / "test.json"
        path.write_text(json.dumps(items), encoding="utf-8")
        return convert_wetrace_json("笔记", path)

    def pack(self, directory, rows, ok=True):
        data = self.root / "rows.jsonl"
        data.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
        run = subprocess.run([sys.executable, "-B", "-X", "utf8", SCRIPTS / "make_obsidian_pack.py",
                              "--input", data, "--state", self.root / "state.json",
                              "--out-dir", self.root / directory, "--analysis-dir", self.root,
                              "--update-state"], capture_output=True, encoding="utf8")
        self.assertEqual(run.returncode == 0, ok, run.stderr)
        if ok:
            return json.loads(run.stdout)["records"]

    def test_same_day_next_day_and_older_omissions(self):
        self.assertEqual(self.pack("first", self.rows(self.item)), 1)
        copied = [dict(self.item, time=t) for t in ("2026-07-01 23:00:00", "2026-07-02", "2025-06-02")]
        rows = self.rows(*copied, self.item)
        self.assertEqual(self.pack("second", rows), 3)
        self.assertEqual(self.pack("third", rows[::-1]), 0)

    def test_wrapped_export_matches_plain_list_and_keeps_same_day_addition(self):
        self.assertEqual(self.pack("initial", self.rows(self.item)), 1)
        path = self.root / "wrapped.json"
        records = [{"datetime": self.item["time"], "from": "me", "text": "A"},
                   {"datetime": "2026-07-01 20:00:00", "from": "me", "text": "B"}]
        for wrapper in ("messages", "records", "list", "data"):
            path.write_text(json.dumps({wrapper: records}), encoding="utf-8-sig")
            rows = convert_wetrace_json("笔记", path)
            self.assertEqual(self.pack(wrapper, rows), 1 if wrapper == "messages" else 0)

    def test_same_content_without_id_preserves_multiplicity(self):
        self.assertEqual(self.pack("a", self.rows(self.item, self.item)), 2)
        rows = self.rows(self.item, dict(self.item, content="B"), self.item, self.item)
        self.assertEqual(self.pack("b", rows), 2)

    def test_duplicate_ids_and_undated(self):
        x = dict(self.item, msgid=42, time="")
        rows = self.rows(x, x, dict(x, msgid=43))
        self.assertEqual(self.pack("new", rows), 2)
        self.assertEqual(self.pack("again", rows), 0)

    def test_does_not_overwrite_or_advance_state_on_failure(self):
        self.pack("same", self.rows(self.item))
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p.name not in ("rows.jsonl", "test.json")}
        self.pack("same", self.rows(dict(self.item, content="B")), ok=False)
        for path, data in before.items():
            self.assertEqual(path.read_bytes(), data)

    def test_old_or_damaged_state_requires_fresh_baseline(self):
        for state in ({"last_imported_through_date": "2026-07-01"}, {"schema_version": 2, "record_keys": ["broken"]}):
            with self.assertRaises(ValueError):
                select_records(self.rows(self.item), state)

    def test_manual_date_filter_remains_opt_in(self):
        rows = self.rows(self.item, dict(self.item, time="2026-07-02"))
        self.assertEqual(len(select_records(rows, {}, since="2026-07-01")[0]), 1)
        self.assertEqual(len(select_records(rows, {})[0]), 2)
