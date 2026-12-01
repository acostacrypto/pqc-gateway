# Experimental methodology

This is the protocol for the local TLS 1.3 lab. The benchmark CLI currently
only parses arguments; no measurements have been collected.

## Research question

On the same machine and local network, what changes in TLS 1.3 handshake
latency, transferred bytes and endpoint CPU time when replacing classical
`X25519` with `X25519MLKEM768`? How often does each condition negotiate the
expected group successfully, and how variable are the observed costs?

We expect the hybrid handshake to transfer more bytes. We test whether
client-observed latency and endpoint CPU time differ; their effect sizes and
directions are empirical results.

## Conditions and controls

| Condition | Scope |
|---|---|
| `X25519` | Classical reference, explicitly selected. |
| `X25519MLKEM768` | Hybrid reference, explicitly selected with the same native OpenSSL 3.5 build and provider. |
| Additional groups, including a potential pure ML-KEM control | Define before collecting their reference data in the group-selection session. Verify capabilities and actual negotiation on the selected stack. |

Use single-group negotiation for the primary comparison. Reuse the same
demo certificate across conditions in a run. Keep its signature algorithm,
trust setup, TLS version, cipher suite, server behavior, hardware and network
constant. Use full handshakes over new TCP connections, with session
resumption and 0-RTT disabled. Verify the server's
identity using the lab trust material configured automatically by
[ADR-0002](adr/ADR-0002-tls-lab-stack-and-trust.md). Check the actual
negotiated group on every run.

Test hybrid-only and compatibility policies separately from the primary
comparison: the compatibility profile allows a different offered-group
list and may negotiate classically. Record the offered, expected and
negotiated groups and any `HelloRetryRequest` in policy tests. Verify whether
each success or failure matches the documented policy. When an experimental
condition requires a different implementation or build, report it separately
and treat the stack change as a potential confounder.

## Required measurements

| Metric | Definition |
|---|---|
| Elapsed handshake time (ms) | Client monotonic-clock interval from just before starting TLS on an established TCP connection to successful handshake completion with certificate verification. Excludes TCP setup, client process startup and application traffic. |
| TLS bytes (bytes) | Count TLS record bytes in each direction from the initial `ClientHello` through the client `Finished`, then sum the two counts. Include record headers and any retry records in that interval. Exclude TCP/IP overhead, retransmitted TCP bytes, application data and post-handshake messages. |
| Endpoint CPU time (ms) | Record user plus system CPU time consumed by the client and by the server in their respective TLS handshake calls. Use per-thread measurements or isolated single-connection workers so unrelated work is excluded. Report both endpoints and their sum, independent of wall-clock time. |
| Connection success (%) | Fraction of measured attempts completing TLS 1.3 with a verified server identity and the expected negotiated group. Retain counts and failure reasons, including timeouts and unexpected groups. |
| Variability | Report median and interquartile range (IQR) for time, CPU and bytes on successful runs; give sample counts and report failures alongside them. |

Before the reference run, use a pilot to validate the instrumentation:
cross-check TLS byte counts against a capture and check that the timing
boundaries exclude connection setup and application traffic. If a measurement
is missing, mark it missing and record why. A pilot without CPU or byte
instrumentation is useful for debugging; the reference dataset requires all
primary metrics.

## Run protocol

1. Record the protocol version, conditions, run order or its seed, timeout,
   repetitions and criteria for invalid measurements before the reference
   run. Start with five warm-up attempts per condition. Retain and flag
   them in the raw data, and exclude them from the summary.
2. Run at least 30 measured attempts per condition. Interleave conditions
   in balanced blocks to limit time-order effects. If more repetitions are
   needed, use the pilot to choose the sample size before the reference run.
3. Keep failed attempts in the denominator. Report measured metrics for
   valid successful attempts and document any technical exclusion separately.
   Preserve slow or large observations that were validly measured.
4. Publish per-condition median and IQR, success counts and rates, and the
   difference in medians between reference conditions. Report null or
   negative differences and explain limits on generalization.

## Data and reproducibility

Save a tidy CSV with one row per attempt and a metadata file for each run.

| CSV fields | Content |
|---|---|
| `run_id`, `timestamp_utc`, `attempt_index`, `block`, `rep`, `warmup` | Link to run metadata, global execution order and warm-up marker. |
| `condition`, `profile`, `group_offered`, `group_expected`, `group_negotiated` | Intended and observed TLS settings. Record no negotiated group when one is unavailable. |
| `handshake_ms`, `bytes_client_to_server`, `bytes_server_to_client`, `bytes_total` | Wall-clock time and TLS traffic by direction and total. |
| `client_cpu_ms`, `server_cpu_ms`, `cpu_total_ms` | CPU time per endpoint and combined. |
| `success`, `failure_reason`, `hello_retry_request` | Connection outcome and retry information. |
| `measurement_issue` | Reason a timing or byte measurement is missing or invalid, distinct from the connection outcome. |

Record the Git revision, image digest or local image ID, actual OpenSSL
version and provider configuration, exact `liboqs`/`oqs-provider` refs when
applicable, instrumentation version, Docker and OS versions, hardware,
architecture, load and network topology. Include all commands and options
needed to reproduce the run and regenerate the analysis.

Use CI for functional validation of the harness, and collect reference
measurements on a documented machine. Publish raw data, metadata and the
analysis with the corresponding revision. Results describe the measured
local stack; hardware acceleration, contention, network conditions and
implementation changes may affect comparisons elsewhere.
