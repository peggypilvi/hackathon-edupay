import json
import re
import unittest

from app.shared.mock_cases import ROOT, load_mock_case


class MockCaseTests(unittest.TestCase):
    def test_each_case_follows_documented_route_and_envelope(self):
        catalog = json.loads((ROOT / "contracts/mock_cases.json").read_text(encoding="utf-8"))
        contract = (ROOT / "docs/API.md").read_text(encoding="utf-8")
        self.assertEqual(set(catalog), {"A", "B", "C", "D"})
        for owner, cases in catalog.items():
            routes = re.findall(rf"^\| {owner} \| (\w+) (\S+) \|", contract, re.M)
            self.assertTrue(any(case[2] < 400 for case in cases.values()))
            self.assertTrue(any(case[2] >= 400 for case in cases.values()))
            for name in cases:
                with self.subTest(owner=owner, case=name):
                    case = load_mock_case(owner, name)
                    self.assertTrue(any(
                        method == case.method and re.fullmatch(
                            re.sub(r"\{[^/{}]+\}", "[^/]+", route), case.path.removeprefix("/api/v1")
                        )
                        for method, route in routes
                    ))
                    if case.status < 400:
                        self.assertIsInstance(case.body["revision"], int)
                        self.assertIn("data", case.body)
                    else:
                        self.assertTrue(case.body["error"]["code"])
                        self.assertTrue(case.body["error"]["message"])

    def test_cases_are_isolated_and_unknown_cases_fail(self):
        first = load_mock_case("A", "obligations")
        first.body["data"].clear()
        self.assertTrue(load_mock_case("A", "obligations").body["data"])
        with self.assertRaises(KeyError):
            load_mock_case("D", "missing")

    def test_shared_tuition_scenario(self):
        obligations = load_mock_case("A", "obligations").body["data"]
        allocation = load_mock_case("B", "allocation").body["data"]
        replan = load_mock_case("C", "replan").body["data"]
        draft = load_mock_case("D", "draft").body["data"]["draft"]
        self.assertEqual(obligations[0]["net_amount"], draft["amount"])
        self.assertEqual(allocation["gaps"][0]["amount"], "11330")
        self.assertEqual(replan["plans"][0]["steps"][0]["amount"], "9330")
