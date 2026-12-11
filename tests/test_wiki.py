import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from engineering_wiki.bundle import load_bundle
from engineering_wiki.cli import DEMO_DIR, demo
from engineering_wiki.store import import_bundle, open_wiki, original, query, status, trace


class WikiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.database = self.root / "wiki.sqlite"
        self.old = load_bundle(DEMO_DIR / "codata-2014.json")
        self.new = load_bundle(DEMO_DIR / "codata-2022.json")
        self.replaces = {"codata-sigma": self.old.sources["codata-sigma"].metadata["sha256"]}

    def trial(self, change=None):
        source = DEMO_DIR / "trial.json"
        document = json.loads(source.read_text(encoding="utf-8"))
        shutil.copyfile(DEMO_DIR / "trial.txt", self.root / "trial.txt")
        if change:
            change(document)
        output = self.root / "trial.json"
        output.write_text(json.dumps(document), encoding="utf-8")
        return output

    def test_current_history_and_original_line(self):
        with open_wiki(self.database) as db:
            demo(db)
            self.assertEqual(list(query(db, "Stefan Boltzmann")), [])
            current = list(query(db, "斯蒂芬-玻尔兹曼常数", candidates=True))
            self.assertEqual(len(current), 1)
            self.assertEqual(current[0]["evidence"][0]["original_lines"], [334, 334])
            historical = list(query(db, "Stefan Boltzmann", candidates=True, history=True))
            self.assertEqual(len(historical), 2)
            old = next(item for item in historical if not item["active"])
            self.assertEqual(trace(db, old["id"])["evidence"][0]["original_lines"], [317, 317])
            destination = self.root / "source.txt"
            original(db, old["evidence"][0]["source"]["revision"], destination)
            self.assertEqual(destination.read_bytes(), (DEMO_DIR / "codata-2014.txt").read_bytes())

    def test_implicit_replacement_rolls_back(self):
        with open_wiki(self.database) as db:
            import_bundle(db, self.old, {})
            with self.assertRaisesRegex(ValueError, "requires --supersedes"):
                import_bundle(db, self.new, {})
            self.assertEqual(status(db)["claims"], 1)
            self.assertEqual(status(db)["runs"], 1)
            self.assertEqual(status(db)["active_sources"][0]["edition"], "2014")

    def test_reviewed_source_needs_reviewed_replacement(self):
        with open_wiki(self.database) as db:
            import_bundle(db, self.old, {}, reviewer="Test operator")
            with self.assertRaisesRegex(ValueError, "cannot replace reviewed source"):
                import_bundle(db, self.new, self.replaces)
            import_bundle(db, self.new, self.replaces, reviewer="Test operator")
            current = list(query(db, "Stefan"))
            self.assertEqual(len(current), 1)
            self.assertEqual(current[0]["status"], "reviewed")
            self.assertEqual(current[0]["evidence"][0]["source"]["edition"], "2022")

    def test_replays_do_not_add_rows(self):
        with open_wiki(self.database) as db:
            demo(db)
            replay = demo(db)
            self.assertTrue(all(entry["replay"] for entry in replay["imports"]))
            self.assertEqual(status(db)["claims"], 3)

    def test_run_identity_rejects_different_content(self):
        with open_wiki(self.database) as db:
            import_bundle(db, self.old, {})
            other = copy.deepcopy(self.old)
            other.claims[0]["title"] = "Different title"
            with self.assertRaisesRegex(ValueError, "run ID"):
                import_bundle(db, other, {})

    def test_wrong_value(self):
        with self.assertRaisesRegex(ValueError, "Measurement, unit or qualifier"):
            load_bundle(DEMO_DIR / "trial-wrong-value.json")

    def test_missing_qualifier(self):
        path = self.trial(lambda doc: doc["claims"][0]["measurement"].update(literal="3%"))
        with self.assertRaisesRegex(ValueError, "qualifier"):
            load_bundle(path)

    def test_truncated_quote_cannot_hide_qualifier(self):
        path = self.trial(lambda doc: doc["claims"][0]["evidence"][1].update(quote="3%."))
        with self.assertRaisesRegex(ValueError, "all cited lines"):
            load_bundle(path)

    def test_wrong_unit(self):
        path = self.trial(lambda doc: doc["claims"][0]["measurement"].update(literal="< 3 kg"))
        with self.assertRaisesRegex(ValueError, "Measurement, unit or qualifier"):
            load_bundle(path)

    def test_uncited_condition(self):
        path = self.trial(lambda doc: doc["claims"][0]["conditions"][0].update(text="different boundary conditions"))
        with self.assertRaisesRegex(ValueError, "Condition is absent"):
            load_bundle(path)

    def test_source_hash_mismatch(self):
        path = self.trial()
        (self.root / "trial.txt").write_text("edited independently", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            load_bundle(path)

    def test_source_path_must_be_local(self):
        path = self.trial(lambda doc: doc["sources"][0].update(file="../external.txt"))
        with self.assertRaisesRegex(ValueError, "inside the bundle directory"):
            load_bundle(path)

    def test_cli_writes_referenced_markdown_and_json(self):
        cli = [sys.executable, "-m", "engineering_wiki", "--db", str(self.database)]
        subprocess.run([*cli, "demo"], check=True, capture_output=True, encoding="utf-8")
        for kind, suffix in [("markdown", "md"), ("jsonl", "jsonl")]:
            out = self.root / f"wiki.{suffix}"
            subprocess.run([*cli, "export", str(out), "--format", kind, "--include-candidates"],
                           check=True, capture_output=True, encoding="utf-8")
            rendered = out.read_text(encoding="utf-8")
            self.assertIn("5.670 374 419", rendered)
            self.assertNotIn("5.670 367", rendered)
            self.assertIn("1,358,950 versus 1,686,138", rendered)


if __name__ == "__main__":
    unittest.main()
