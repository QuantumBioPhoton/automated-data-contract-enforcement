"""Versioned, strict record contracts and backward-compatibility checks."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

TYPES = {"string", "integer", "number", "boolean", "timestamp"}
VERSION = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


@dataclass(frozen=True)
class Finding:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class Field:
    type: str
    required: bool = True
    nullable: bool = False
    enum: tuple[Any, ...] | None = None
    minimum: int | float | None = None
    maximum: int | float | None = None
    pattern: str | None = None


@dataclass(frozen=True)
class Contract:
    name: str
    version: str
    owner: str
    fields: dict[str, Field]
    keys: tuple[str, ...]
    allow_unknown: bool = False

    @classmethod
    def load(cls, path: str | Path) -> Contract:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not all(isinstance(data.get(k), str) and data[k].strip()
                   for k in ("name", "version", "owner")):
            raise ValueError("Contract name, version and owner are required")
        if not VERSION.fullmatch(data["version"]):
            raise ValueError("version must use major.minor.patch")
        fields: dict[str, Field] = {}
        for name, spec in data["fields"].items():
            f = Field(**{**spec, **({"enum": tuple(spec["enum"])} if "enum" in spec else {})})
            if f.type not in TYPES:
                raise ValueError(f"{name}: unsupported type {f.type}")
            if type(f.required) is not bool or type(f.nullable) is not bool:
                raise ValueError(f"{name}: required and nullable must be boolean")
            if f.pattern is not None:
                if f.type != "string":
                    raise ValueError(f"{name}: pattern requires string")
                re.compile(f.pattern)
            if f.minimum is not None or f.maximum is not None:
                if f.type not in {"integer", "number"}:
                    raise ValueError(f"{name}: numeric bounds require a numeric type")
                for bound in (f.minimum, f.maximum):
                    if bound is not None and not _number(bound):
                        raise ValueError(f"{name}: invalid numeric bound")
                if f.minimum is not None and f.maximum is not None and f.minimum > f.maximum:
                    raise ValueError(f"{name}: minimum exceeds maximum")
            if f.enum is not None and (not f.enum or any(_check_value(f, x) for x in f.enum)):
                raise ValueError(f"{name}: enum values must satisfy field constraints")
            fields[name] = f
        keys = tuple(data.get("keys", []))
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate key fields")
        for name in keys:
            if name not in fields or not fields[name].required or fields[name].nullable:
                raise ValueError(f"{name}: keys must be required and nonnullable")
        allow_unknown = data.get("allow_unknown", False)
        if type(allow_unknown) is not bool:
            raise ValueError("allow_unknown must be boolean")
        return cls(data["name"], data["version"], data["owner"], fields, keys, allow_unknown)


def _number(value: Any) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return Decimal(str(value)).is_finite()
    except InvalidOperation:
        return False


def _timestamp(value: Any) -> bool:
    if not isinstance(value, str) or "T" not in value:
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


def _check_value(field: Field, value: Any) -> tuple[str, str] | None:
    if value is None:
        return None if field.nullable else ("NULL_NOT_ALLOWED", "Null is not permitted")
    valid = {
        "string": lambda: type(value) is str,
        "integer": lambda: type(value) is int,
        "number": lambda: _number(value),
        "boolean": lambda: type(value) is bool,
        "timestamp": lambda: _timestamp(value),
    }[field.type]()
    if not valid:
        return ("TYPE_MISMATCH", f"Expected {field.type}")
    if field.enum is not None and not any(type(value) is type(x) and value == x for x in field.enum):
        return ("ENUM_VIOLATION", "Value is outside the permitted set")
    if field.minimum is not None and value < field.minimum:
        return ("BELOW_MINIMUM", "Value is below permitted minimum")
    if field.maximum is not None and value > field.maximum:
        return ("ABOVE_MAXIMUM", "Value exceeds permitted maximum")
    if field.pattern is not None and not re.fullmatch(field.pattern, value):
        return ("PATTERN_VIOLATION", "Value does not match the field pattern")
    return None


def validate_record(contract: Contract, record: Any, path: str = "$") -> list[Finding]:
    if not isinstance(record, dict):
        return [Finding("NOT_OBJECT", path, "Record must be a JSON object")]
    findings = []
    for name, field in contract.fields.items():
        location = f"{path}.{name}"
        if name not in record:
            if field.required:
                findings.append(Finding("MISSING_REQUIRED", location, "Required field missing"))
            continue
        error = _check_value(field, record[name])
        if error:
            findings.append(Finding(error[0], location, error[1]))
    if not contract.allow_unknown:
        for name in sorted(record.keys() - contract.fields.keys()):
            findings.append(Finding("UNKNOWN_FIELD", f"{path}.{name}", "Field is not declared"))
    return findings


def validate_batch(contract: Contract, records: list[Any]) -> dict:
    seen = set()
    rows = []
    for index, record in enumerate(records, start=1):
        findings = validate_record(contract, record, f"$[{index}]")
        if not findings and contract.keys:
            key = tuple(record[k] for k in contract.keys)
            if key in seen:
                findings.append(Finding("DUPLICATE_KEY", f"$[{index}]", "Duplicate business key in batch"))
            seen.add(key)
        if findings:
            rows.append({"row": index, "findings": [f.__dict__ for f in findings]})
    return {
        "contract": contract.name, "version": contract.version, "owner": contract.owner,
        "records": len(records), "accepted": len(records) - len(rows),
        "rejected": len(rows), "violations": rows,
    }


def compatibility(old: Contract, new: Contract) -> list[Finding]:
    """Conservative backward check: records valid under old must remain valid under new."""
    findings = []

    def add(code: str, path: str, message: str) -> None:
        findings.append(Finding(code, path, message))

    if old.name != new.name:
        add("CONTRACT_ID_CHANGED", "$.name", "Contract identity must remain stable")
    if old.keys != new.keys:
        add("KEY_CHANGED", "$.keys", "Business key definition changed")
    if old.allow_unknown and not new.allow_unknown:
        add("UNKNOWN_POLICY_TIGHTENED", "$.allow_unknown", "Unknown fields are now rejected")
    for name, previous in old.fields.items():
        path = f"$.fields.{name}"
        current = new.fields.get(name)
        if current is None:
            if not new.allow_unknown:
                add("FIELD_REMOVED", path, "Previously valid records may contain this field")
            continue
        if previous.type != current.type and not (previous.type == "integer" and current.type == "number"):
            add("TYPE_CHANGED", path, "Field type is no longer compatible")
        if not previous.required and current.required:
            add("REQUIRED_TIGHTENED", path, "Optional field became required")
        if previous.nullable and not current.nullable:
            add("NULLABILITY_TIGHTENED", path, "Null is no longer allowed")
        if current.enum is not None and (previous.enum is None or any(
            not any(type(x) is type(y) and x == y for y in current.enum) for x in previous.enum
        )):
            add("ENUM_TIGHTENED", path, "Previously permitted values may be rejected")
        if current.minimum is not None and (previous.minimum is None or current.minimum > previous.minimum):
            add("MINIMUM_TIGHTENED", path, "Minimum increased")
        if current.maximum is not None and (previous.maximum is None or current.maximum < previous.maximum):
            add("MAXIMUM_TIGHTENED", path, "Maximum decreased")
        if current.pattern and current.pattern != previous.pattern:
            add("PATTERN_CHANGED", path, "Pattern change requires explicit review")
    for name, field in new.fields.items():
        if name not in old.fields:
            if field.required:
                add("REQUIRED_FIELD_ADDED", f"$.fields.{name}", "New field is required")
            elif old.allow_unknown:
                add("UNKNOWN_FIELD_CONSTRAINED", f"$.fields.{name}", "Previously unconstrained field now has rules")
    return findings


def assess_change(old: Contract, new: Contract) -> dict:
    findings = compatibility(old, new)
    before = tuple(map(int, old.version.split(".")))
    after = tuple(map(int, new.version.split(".")))
    version_increased = after > before
    major_increased = after[0] > before[0]
    # A major release is versioned correctly but still requires a consumer migration.
    release_valid = version_increased and (not findings or major_increased) and old.name == new.name
    return {"contract": new.name, "previous": old.version, "candidate": new.version,
            "backward_compatible": not findings, "version_policy_passed": release_valid,
            "migration_required": bool(findings),
            "findings": [f.__dict__ for f in findings]}
