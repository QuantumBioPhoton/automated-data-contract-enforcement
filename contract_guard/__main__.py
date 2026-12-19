"""Command-line contract checks for ingestion and release pipelines."""
import argparse
import json
import sys
from pathlib import Path

from .core import Contract, assess_change, validate_batch


def main() -> int:
    parser = argparse.ArgumentParser(description="Enforce versioned data contracts")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("contract")
    validate.add_argument("records", help="JSON Lines file")
    diff = commands.add_parser("compare")
    diff.add_argument("baseline")
    diff.add_argument("candidate")
    diff.add_argument("--allow-breaking", action="store_true",
                      help="Permit a correctly versioned breaking release after migration approval")
    args = parser.parse_args()
    try:
        if args.command == "validate":
            contract = Contract.load(args.contract)
            records = [json.loads(line) for line in Path(args.records).read_text(encoding="utf-8").splitlines() if line.strip()]
            result = validate_batch(contract, records)
            passed = result["rejected"] == 0
        else:
            result = assess_change(Contract.load(args.baseline), Contract.load(args.candidate))
            passed = result["version_policy_passed"] and (
                result["backward_compatible"] or args.allow_breaking
            )
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
