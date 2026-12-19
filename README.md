# Automated Data Contract Enforcement

A reference implementation for treating data contracts as deployable engineering controls, rather than documentation that falls out of sync with production.

## The problem

A commerce producer can deliver syntactically valid records that violate downstream assumptions: missing identifiers, invalid quantities, changed currency values, or an incompatible schema release. Detecting these errors after an analytical model has been refreshed transfers the cost of a producer defect to every consumer.

This project separates two controls:

- **Runtime validation:** reject records that do not satisfy the deployed contract.
- **Release-time compatibility:** block schema changes that would cause previously valid records to be rejected, unless an explicitly approved migration permits a major-version release.

## Architecture

```mermaid
flowchart LR
    P[Producer] --> V[Record validation]
    C[(Versioned contract)] --> V
    V -->|Accepted| D[Consumer boundary]
    V -->|Rejected| R[Structured findings]
    B[Baseline contract] --> G[Compatibility gate]
    N[Candidate contract] --> G
    G -->|Compatible and versioned| C
    G -->|Breaking or invalid version| M[Migration review]
```

The boundary is intentionally infrastructure-independent. The validator returns structured findings and an exit status; an orchestrator can decide how to route accepted records or persist rejected records. No customer payload values are copied into ordinary validation findings.

## Run it

Requires Python 3.11+; no third-party packages or credentials are necessary. Execute the commands from the repository root.

```bash
python -m unittest discover -s tests -v
python -m contract_guard validate contracts/order.v1.json samples/orders.valid.jsonl
python -m contract_guard validate contracts/order.v1.json samples/orders.invalid.jsonl
python -m contract_guard compare contracts/order.v1.json contracts/order.v1_1.json
python -m contract_guard compare contracts/order.v1.json contracts/order.v2_breaking.json
```

The invalid fixture and breaking change intentionally return exit status 1. The candidate version 2.0.0 uses the correct major-version increment but is still blocked by the default consumer compatibility gate. After explicit approval outside this program, use `--allow-breaking` to permit a correctly versioned breaking release.

### Example contract

```json
{
  "name": "commerce.order-created",
  "version": "1.0.0",
  "owner": "commerce-platform",
  "allow_unknown": false,
  "keys": ["order_id"],
  "fields": {
    "order_id": {"type": "string", "pattern": "ORD-[0-9]{4}"},
    "quantity": {"type": "integer", "minimum": 1}
  }
}
```

The full example includes SKU, currency, an offset-aware timestamp and an optional customer reference.

### Expected results

| Scenario | Expected result |
|---|---|
| Valid two-record producer fixture | 2 accepted; exit 0 |
| Invalid four-record fixture | 1 accepted, 3 rejected; exit 1 |
| Add optional sales channel | Backward compatible; exit 0 |
| Increase the minimum order quantity | Breaking change; migration required; exit 1 |

Actual output examples are in [examples/](examples/).

## Design decisions

The contract declares producer ownership, supported field types, requiredness, nullability, numeric bounds, enumerations, string patterns, unknown-field policy, and composite business keys. Validation distinguishes missing fields from explicit nulls and booleans from integers. Batch uniqueness checks operate within the supplied records.

The compatibility gate is deliberately conservative. A field removal, tightening of constraints, changed pattern, or altered key is treated as potentially breaking; regex equivalence is not inferred. This is **backward** compatibility (new validator accepts old-format records), not a guarantee that old consumers accept every new-format record.

| Exit status | Meaning |
|---|---|
| 0 | All records accepted, or change permitted |
| 1 | Record violations or blocked contract change |
| 2 | Invalid input or contract definition |

## Repository map

- `contract_guard/core.py` — contract model, validation, compatibility and release policy
- `contract_guard/__main__.py` — command-line boundary
- `contracts/` — baseline and candidate releases
- `samples/` — synthetic JSON Lines fixtures
- `tests/` — contract and exit-status tests
- `examples/` — reproducible validation reports
- `docs/architecture.md` — ownership, deployment and operational decisions
- `.github/workflows/checks.yml` — test and compatibility checks on changes

## Scope

A portable reference implementation, not a complete schema registry or governance platform. It supports flat JSON records, batch-local uniqueness, and the listed scalar constraints; nested structures, global uniqueness, distributed enforcement, migration orchestration and authorization are extension points. The fixtures are fictional and contain no customer records.
