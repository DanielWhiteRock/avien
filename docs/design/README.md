# Design documents

Status: design agreed, not built yet.

| Document | Covers | Diagrams |
|---|---|---|
| [01 ERD and indexing](01-erd-and-indexing.md) | Seven tables, constraints, indexes | ERD |
| [02 Data flow](02-data-flow.md) | File to searchable chunk; question to ranked passages | Two flowcharts |
| [03 Workflow and events](03-workflow-and-events.md) | Containers, first start, MCP session, states | Component map, two sequences, two state diagrams |
| [04 Error handling and recovery](04-error-handling-and-recovery.md) | Error taxonomy, interrupted ingest, failure scenarios | Flowchart |
| [05 Security](05-security.md) | Trust boundaries, threats and controls | Trust boundary |
| [06 Monitoring and alerting](06-monitoring-and-alerting.md) | Traces, logs, metrics, alerts | Measuring points |
| [07 Interfaces](07-interfaces.md) | Domain types, ports, MCP tools, commands | Port map |
| [08 Dependencies](08-dependencies.md) | Libraries, settings, layers, folder layout | Layers, startup order |
| [09 Technology and trade-offs](09-technology-and-tradeoffs.md) | What was chosen, what was not, what it costs | — |
| [10 Evaluation and verification](10-evaluation-and-verification.md) | Question sets, metrics, judge, overfitting check | Two flowcharts |
| [11 Scaling path](11-scaling-path.md) | 10x content, 10x requests, frequent changes | Flowchart |

The agreed design these expand on:
[`../superpowers/specs/2026-12-16-rag-mcp-design.md`](../superpowers/specs/2026-12-16-rag-mcp-design.md).
