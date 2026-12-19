# Architecture decisions

## ADR-001: Enforce contracts at both deployment and ingestion boundaries

**Status:** Accepted for the reference implementation.

**Context:** Producers change independently of analytical consumers. A runtime validator alone detects changes too late; a release check alone cannot guarantee actual producer data is valid.

**Decision:** Treat the contract as a versioned artifact. Validate proposed changes against the deployed baseline before release, then validate producer data against the deployed version. A nonzero exit status blocks the corresponding workflow. A breaking major version requires explicit migration approval; the CLI flag is a release gate, not an approval system.

**Consequences:** Consumers gain predictable expectations and actionable failure codes. Teams must coordinate when a genuinely breaking change is needed. Some safe regex changes may be flagged for review.

## Ownership and response

| Responsibility | Accountable party |
|---|---|
| Define meaning, keys and allowed values | Producing domain owner |
| Declare consumer requirements and migration readiness | Consuming domain owner |
| Maintain validation and release automation | Platform engineering |
| Investigate rejected records and correct at source | Producing domain owner |
| Review changes with cross-domain impact | Architecture/governance review |

## Deployment path

In a multi-domain deployment, store immutable, reviewed contracts in a registry, resolve versions from deployment configuration, and include the contract ID/version in each run's metrics. Configure the pipeline to fail closed when a required contract cannot be loaded. Track count and distribution of violations by code, not raw field values. Store rejected data only where access, retention and remediation responsibilities are defined.

## Test focus

- Missing versus nullable values; incorrect scalar types.
- Business-key duplicates in the submitted batch.
- Required fields, enums, numeric limits and timestamp offsets.
- Compatibility of optional additions and tightening changes.
- Exit codes suitable for workflow enforcement.

## Limitations and next steps

The compatibility algorithm uses conservative rules, not formal schema-subsumption proofs. It is scoped to flat fields, not nested JSON schemas. A producer may need two versions during migration; registry resolution, consumer acknowledgements and observability are separate capabilities.
