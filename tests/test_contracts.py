import json
import subprocess
import sys
import unittest
from pathlib import Path

from contract_guard.core import Contract, assess_change, validate_batch, validate_record

ROOT = Path(__file__).resolve().parents[1]


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.old = Contract.load(ROOT / "contracts/order.v1.json")
        self.good = json.loads((ROOT / "samples/orders.valid.jsonl").read_text().splitlines()[0])

    def test_valid(self):
        self.assertEqual(validate_record(self.old, self.good), [])

    def test_boolean_not_integer(self):
        self.assertEqual(validate_record(self.old, dict(self.good, quantity=True))[0].code, "TYPE_MISMATCH")

    def test_null_required(self):
        self.assertEqual(validate_record(self.old, dict(self.good, sku=None))[0].code, "NULL_NOT_ALLOWED")

    def test_nullable_optional(self):
        self.assertEqual(validate_record(self.old, dict(self.good, customer_reference=None)), [])

    def test_missing(self):
        row = dict(self.good)
        del row["order_id"]
        self.assertEqual(validate_record(self.old, row)[0].code, "MISSING_REQUIRED")

    def test_strict_schema(self):
        self.assertEqual(validate_record(self.old, dict(self.good, extra="x"))[0].code, "UNKNOWN_FIELD")

    def test_timestamp_requires_offset(self):
        self.assertEqual(validate_record(self.old, dict(self.good, occurred_at="2026-01-01T12:00:00"))[0].code, "TYPE_MISMATCH")

    def test_enum_and_numeric_constraints(self):
        codes = {x.code for x in validate_record(self.old, dict(self.good, currency="EUR", quantity=0))}
        self.assertEqual(codes, {"ENUM_VIOLATION", "BELOW_MINIMUM"})

    def test_duplicates(self):
        report = validate_batch(self.old, [self.good, self.good])
        self.assertEqual((report["accepted"], report["rejected"]), (1, 1))
        self.assertEqual(report["violations"][0]["findings"][0]["code"], "DUPLICATE_KEY")

    def test_compatible_addition(self):
        new = Contract.load(ROOT / "contracts/order.v1_1.json")
        self.assertTrue(assess_change(self.old, new)["backward_compatible"])

    def test_breaking_major_requires_migration(self):
        result = assess_change(self.old, Contract.load(ROOT / "contracts/order.v2_breaking.json"))
        self.assertTrue(result["version_policy_passed"])
        self.assertTrue(result["migration_required"])
        self.assertFalse(result["backward_compatible"])

    def test_same_version_fails(self):
        self.assertFalse(assess_change(self.old, self.old)["version_policy_passed"])

    def test_cli_blocks_breaking_major_by_default(self):
        args = [sys.executable, "-m", "contract_guard", "compare",
                "contracts/order.v1.json", "contracts/order.v2_breaking.json"]
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        approved = subprocess.run(args + ["--allow-breaking"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(approved.returncode, 0)

    def test_cli_blocks_bad_batch(self):
        result = subprocess.run([sys.executable, "-m", "contract_guard", "validate",
                                 "contracts/order.v1.json", "samples/orders.invalid.jsonl"],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["rejected"], 3)


if __name__ == "__main__":
    unittest.main()
