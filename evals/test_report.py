import tempfile
import unittest
from pathlib import Path

from retrieval import parse as parse_retrieval
from run import compare, parse_results, render


class ReportTests(unittest.TestCase):
    def test_retrieval_uses_actual_gate(self):
        line = "gate 0.10: hit@3 0.80 (line 0.8)  MRR 0.60 (line 0.6)  off-topic passed 0/14 (line 0)  "
        log = (f"English, 83 questions:\n{line}PASS\nHinglish, 20 questions:\n{line}FAIL\n"
               "GATE: FAIL at gate 0.1\n")
        result = parse_retrieval(log)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["groups"]["Hinglish"]["questions"], 20)
        with self.assertRaises(ValueError):
            parse_retrieval(log.split("GATE:")[0])
        with self.assertRaises(ValueError):
            parse_retrieval(log.replace("GATE: FAIL", "GATE: PASS"))

    def test_status_and_missing_cases(self):
        with tempfile.TemporaryDirectory() as folder:
            xml = Path(folder) / "result.xml"
            xml.write_text(
                '<testsuite><testcase name="one"/><testcase name="two"><failure/></testcase>'
                '<testcase name="three"><skipped/></testcase>'
                '<testcase name="four"><error/></testcase></testsuite>'
            )
            rows = parse_results(xml, "kb")
            self.assertEqual([r["status"] for r in rows], ["pass", "fail", "untested", "fail"])
            xml.write_text("<testsuite/>")
            with self.assertRaises(ValueError):
                parse_results(xml, "kb")

    def test_diff_and_escaping(self):
        old = [{"id": "a", "status": "pass"}, {"id": "b", "status": "pass"}]
        new = [{"id": "a", "status": "fail"}, {"id": "<b>", "status": "untested"}]
        changes = compare(new, old)
        self.assertEqual(len(changes), 3)
        self.assertIn("a  pass → fail", changes)
        self.assertIn("b  pass → absent", changes)
        self.assertEqual(compare(old, old), [])
        html = render({"time": "now", "checks": new, "baseline": "old", "changes": changes, "errors": []})
        self.assertIn("&lt;b&gt;", html)
        self.assertNotIn("<b>", html)


if __name__ == "__main__":
    unittest.main()
