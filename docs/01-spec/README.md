# 01-spec

Authoritative specifications for Docket.

| Artifact | Role |
|---|---|
| [docket-domain-model.md](docket-domain-model.md) | Source of truth for entities, constraints, and state machines. |
| [docket-feature-spec.md](docket-feature-spec.md) | Functional behavior and business rules derived from 4Minitz archaeology and ADRs. |
| [docket-openapi.yaml](docket-openapi.yaml) | Transactional REST API contract (derived from the domain model; implemented identically by `docket-azure` and `docket-portable`). |
| [docket-ontology.v1.ossie.yaml](docket-ontology.v1.ossie.yaml) | Certified v1 semantic ontology in portable [Apache Ossie](https://ossie.apache.org/) YAML format covering Docket's unmodified 12-table v1 schema (see [ADR-011](../02-architecture/ADR-011-enterprise-consumption-and-semantic-ontology.md)). Importable into NVIDIA Auto-Ontology (`Settings → Import / Export` or `POST /api/model/import`) or any Ossie-compatible semantic engine for read-only enterprise analytics and MCP consumption. |
