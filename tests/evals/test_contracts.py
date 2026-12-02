"""Offline contract tests for scenario and executable host-case linkage."""
import copy
import json
from pathlib import Path
import unittest

from validate_contracts import validate_contracts

HERE = Path(__file__).resolve().parent


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scenarios = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))
        cls.host_cases = json.loads((HERE / "host_cases.json").read_text(encoding="utf-8"))

    def test_repository_contract_is_valid(self):
        errors = validate_contracts(self.scenarios, self.host_cases)
        self.assertEqual(errors, [])

    def test_unknown_scenario_reference_fails(self):
        host_cases = copy.deepcopy(self.host_cases)
        host_cases["cases"][0]["scenario_ids"] = ["does_not_exist"]
        errors = validate_contracts(self.scenarios, host_cases)
        self.assertTrue(any("unknown scenario" in error for error in errors))

    def test_host_scenario_without_case_fails(self):
        host_cases = copy.deepcopy(self.host_cases)
        host_cases["cases"][0]["scenario_ids"] = ["host_security_bug_escalation_checkpoint"]
        errors = validate_contracts(self.scenarios, host_cases)
        self.assertTrue(any("marked host but has no executable case" in error for error in errors))

    def test_manual_scenario_cannot_be_linked(self):
        host_cases = copy.deepcopy(self.host_cases)
        host_cases["cases"][0]["scenario_ids"] = ["feature_missing_business_rule"]
        errors = validate_contracts(self.scenarios, host_cases)
        self.assertTrue(any("referenced by a host case but marked manual" in error for error in errors))

    def test_duplicate_scenario_ids_fail(self):
        host_cases = copy.deepcopy(self.host_cases)
        host_cases["cases"][0]["scenario_ids"].append(host_cases["cases"][0]["scenario_ids"][0])
        errors = validate_contracts(self.scenarios, host_cases)
        self.assertTrue(any("duplicate scenario_ids" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
