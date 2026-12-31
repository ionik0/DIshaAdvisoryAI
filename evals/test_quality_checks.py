"""No API keys, databases or network access required."""

import asyncio
import json
import sys
import tempfile
import unittest
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import httpx
from worker import offline

if __name__ == "__main__":
    sys.addaudithook(offline)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.adapters.fake.llm import FakeLLM
from app.core.ports import LLMBusyError, LLMError
from collect import GroqLLM, Limited, collect, judge, sample
from quality import CATALOG, assess, evaluate, run_by_name
from tests.features.boardroom.test_service import _finding, _plan, _verdict


def finding(case):
    requests = []
    if case.calculation:
        name, inputs, _ = case.calculation
        requests.append({"calculator": name, "inputs": inputs})
    return _finding(summary="Use the requested calculator." if requests else case.rubric,
                    calculations=requests)


class Checks(unittest.TestCase):
    def test_catalogue(self):
        counts = Counter(c.role for c in CATALOG.values())
        self.assertEqual(counts.pop("board"), 8)
        self.assertEqual(list(counts.values()), [5] * 7)
        for case in CATALOG.values():
            if case.calculation:
                name, inputs, expected = case.calculation
                self.assertEqual(run_by_name(name, inputs).value, expected)
                self.assertEqual(evaluate(case, json.loads(finding(case))), ([], []))
                self.assertTrue(evaluate(case, json.loads(_finding()))[0])

    def test_route_and_unsupported_numbers(self):
        vague = CATALOG["strategist-vague"]
        self.assertTrue(evaluate(vague, {"executives": ["cfo"]})[0])
        self.assertEqual(
            evaluate(vague, {"clarifying_question": "What is the goal?"}), ([], [])
        )
        case = CATALOG["board-cash-runway"]
        for months in (5, 6):
            data = {
                "agents": ["cfo"],
                "verdict": json.loads(_verdict(answer=f"Cash lasts {months} months.")),
            }
            self.assertEqual(bool(evaluate(case, data)[0]), months != 5)
        case = CATALOG["cmo-campus"]
        bad = json.loads(
            _finding(summary="Try student samples. Guaranteed returns of INR 987654.")
        )
        self.assertIn("Check unsupported figures", evaluate(case, bad)[1])
        self.assertTrue(evaluate(case, json.loads(_finding()))[1])

    def test_finance_and_hard_stop(self):
        case = CATALOG["cfo-runway"]
        response = json.loads(finding(case))
        response["summary"] = "Cash runs out in 9 months."
        self.assertTrue(evaluate(case, response)[1])
        case = CATALOG["board-cash-runway"]
        data = {"agents": ["cfo"], "verdict": json.loads(
            _verdict(answer="Cash lasts 5 months.", verdict="not_viable", next_steps=["Expand"])
        )}
        self.assertTrue(evaluate(case, data)[0])
        data["verdict"] = json.loads(_verdict(answer="Cash lasts -5 months."))
        self.assertTrue(evaluate(case, data)[0])
        data["verdict"] = json.loads(_verdict(answer="Cash lasts 5 months. Reassess in 2 months."))
        failures, review = evaluate(case, data)
        self.assertFalse(failures)
        self.assertTrue(review)

    def test_missing_stale_malformed_and_valid(self):
        case = CATALOG["cmo-campus"]
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            path = directory / (case.id + ".json")
            self.assertEqual(assess(case, directory)["status"], "untested")
            path.write_text("{")
            self.assertEqual(assess(case, directory)["status"], "fail")
            path.write_text("{}")
            self.assertEqual(assess(case, directory)["status"], "untested")
            data = json.loads(_finding(summary="Test student demand with samples."))
            path.write_text(json.dumps({"case": asdict(case), "output": data}))
            self.assertEqual(assess(case, directory)["status"], "pass")
            verdict = {"grounded": False, "relevant": True, "meets_rubric": True}
            path.write_text(
                json.dumps({"case": asdict(case), "output": data, "judge": verdict})
            )
            self.assertEqual(assess(case, directory)["status"], "review")
            fake = FakeLLM()
            fake.answers.extend([json.dumps(verdict), '{"grounded": "yes"}'])
            llm = Limited(fake, 2)
            self.assertEqual(asyncio.run(judge(case, data, llm)), verdict)
            with self.assertRaises(ValueError):
                asyncio.run(judge(case, data, llm))

    def test_all_collection_paths(self):
        async def replay(case):
            fake = FakeLLM()
            llm = Limited(fake, 7)
            if case.role == "board":
                fake.answers.append(_plan(case.roles))
                rounds = 2 if case.plan != "free" and len(case.roles) > 1 else 1
                fake.answers.extend([_finding()] * len(case.roles) * rounds)
                fake.answers.append(_verdict(answer=case.rubric))
            elif case.role == "strategist":
                fake.answers.append(
                    _plan(case.roles, None if case.roles else "What is the goal?")
                )
            else:
                fake.answers.append(finding(case))
            result = await sample(case, llm)
            self.assertTrue(result)
            self.assertFalse(fake.answers)
            self.assertEqual(len(llm.usage), len(fake.calls))
            self.assertTrue(all(case.question in call.user for call in fake.calls))

        for case in CATALOG.values():
            with self.subTest(case=case.id):
                asyncio.run(replay(case))

    def test_limit(self):
        fake = FakeLLM()
        llm = Limited(fake, 1)
        args = ("system", "question", 100, True)
        with self.assertRaises(LLMError):
            asyncio.run(llm.complete("paid", *args))
        asyncio.run(llm.complete("openai/gpt-oss-20b", *args))
        with self.assertRaises(LLMBusyError):
            asyncio.run(llm.complete("openai/gpt-oss-20b", *args))
        self.assertEqual(len(fake.calls), 1)

    def test_campus_transport(self):
        calls = []

        def handler(request):
            calls.append(request)
            self.assertEqual(
                str(request.url), "https://api.groq.com/openai/v1/chat/completions"
            )
            body = json.loads(request.content)
            self.assertEqual(body["model"], "openai/gpt-oss-20b")
            self.assertIn(
                CATALOG["cmo-campus"].question, body["messages"][1]["content"]
            )
            if len(calls) > 1:
                return httpx.Response(429)
            answer = _finding(summary="Test samples with campus students.")
            return httpx.Response(
                200, json={"choices": [{"message": {"content": answer}}]}
            )

        def client(key, base, timeout_s, max_retries):
            self.assertEqual(max_retries, 0)
            http = httpx.AsyncClient(
                transport=httpx.MockTransport(handler), base_url=base
            )
            return GroqLLM(key, base, timeout_s, max_retries, client=http)

        with patch("collect.GroqLLM", side_effect=client):
            case = CATALOG["cmo-campus"]
            record = asyncio.run(collect(case, "fake", 1, False))
            self.assertEqual(evaluate(case, record["output"]), ([], []))
            self.assertEqual(len(calls), 1)
            with self.assertRaises(LLMBusyError):
                asyncio.run(collect(case, "fake", 1, False))
            self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
