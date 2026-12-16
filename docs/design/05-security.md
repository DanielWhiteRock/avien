# Security

Scope: a local, single-user proof of concept. Controls marked *paper* are described, not built.

## Trust boundaries

```mermaid
flowchart LR
    subgraph untrusted [Untrusted]
        DOC[Ingested documents and URLs]
    end
    subgraph trusted [Trusted: this machine]
        APP[app]
        PG[(postgres)]
        CC[Claude Code]
    end
    DOC --> APP
    APP --> PG
    APP -->|passages| CC
```

The important boundary is the first one. A passage ends up in front of Claude Code, which can edit
files and run commands.

## Threats and controls

| Threat | Control | Status |
|---|---|---|
| Instructions hidden in an ingested document | Passages are returned as structured data labelled with their source; the server's instructions tell Claude to treat them as reference text. This lowers the risk but cannot remove it. Claude Code's own permission prompts remain the real barrier | Built, partial |
| URL ingest used to reach internal services | `http` and `https` only; private, loopback and link-local addresses refused; every redirect checked again; the connection uses the address that was checked | Built |
| Path ingest used to read secrets | Only `/inbox` and `/docs` are mounted, read-only; links resolved before the check | Built |
| Huge or hostile files | Size limit, download timeout, PDF page limit | Built |
| SQL injection | Parameterised queries only, including the keyword query | Built |
| Leaked credentials | There are none: the server uses no key. The answer evaluation uses the developer's own Claude login, on the host only | Built |
| Tampered model file | Pinned revision and checksum at build | Built |
| Container privileges | Non-root user; Postgres not published to the host | Built |
| Vulnerable libraries | Lockfile, and `make audit` before a release | Built |
| Several users or tenants | Authentication, and a tenant column with row-level security | Paper |

## Personal data

Aiven's docs contain none. A reviewer's document might, and its text is stored in Postgres, in
traces and, through Claude Code, sent to Anthropic. `rag delete <uri>` removes the source and its chunks, and
`make down` deletes everything. Logs carry ids, counts and timings, never document text or queries.

## Licence

The docs are published under CC BY 4.0. We clone them rather than copy them into this repository.
The golden set quotes short passages and credits Aiven.
