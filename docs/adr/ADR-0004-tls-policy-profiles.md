# ADR-0004: TLS policy profiles of the lab

- **Status:** Accepted
- **Date:** 2026-12-29
- **Follows:** [ADR-0002](ADR-0002-tls-lab-stack-and-trust.md), which plans
  several hybrid-only profiles and a compatibility profile.

## Context

With OpenSSL 3.5.10, the order of a server's group list does not by itself make
the server prefer hybrids. We tested `s_server` and `s_client` with a server
accepting `X25519MLKEM768` and `x25519`, and a client supporting both that
lists `x25519` first:

| Server list | Negotiated |
|---|---|
| `X25519MLKEM768:x25519` | `x25519`, also with `-serverpref` |
| `X25519MLKEM768/x25519` | `X25519MLKEM768`, after a `HelloRetryRequest` |

A colon-separated list is one preference level, where the client's choice wins.
`/` separates levels, and the server takes a shared group of an earlier level
even if the client sent no key share for it.

## Decision

| Profile | Port | Accepted groups | Classical-only client |
|---|---|---|---|
| `strict-standard` | 4436 | `X25519MLKEM768` | Rejected |
| `strict-all` | 4434 | The 12 compared hybrids | Rejected |
| `strict-code` | 4438 | The 8 hybrids with BIKE or HQC | Rejected |
| `compatible` | 4437 | `X25519MLKEM768`, else `x25519` or `secp384r1` | Accepted, reported as classical |

- [`docker/tls-profiles.conf`](../../docker/tls-profiles.conf) is the only
  definition. The server and `check` read it.
- `strict-standard` uses only OpenSSL's `default` provider and is the intended
  default for the gateway. `strict-code` depends on experimental libraries and
  exists to study code-based hybrids.
- Ports 4433 (16 groups) and 4435 (measurement) apply no policy and are
  unchanged, so earlier benchmark runs stay comparable.

## Consequences

- A client that supports a hybrid but lists a classical group first pays one
  extra round trip on `compatible`.
- `compatible` prefers only `X25519MLKEM768`. A client offering `x25519` and
  some other hybrid gets `x25519`.
- Inside a strict profile the client's order chooses among the hybrids. To make
  the server rank them, separate them with `/`.
- `secp256r1` is not among the compared groups, so clients that offer no other
  classical group cannot connect to `compatible`.
- A rejected connection shows that the listener enforces its list. It is not a
  statement about other TLS servers or libraries.
