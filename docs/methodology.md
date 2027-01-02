# Experimental methodology

This is the protocol for the local TLS 1.3 lab. The first reference run is analysed in
[`results/2026-12-29-reference-run`](results/2026-12-29-reference-run/README.md).

## Research question

On the same machine and local network, what changes in TLS 1.3 handshake
latency, transferred bytes and endpoint CPU time when a classical group is
replaced by a hybrid group that keeps the same classical component? How often
does each condition negotiate the expected group, and how variable are the
observed costs?

We expect hybrid handshakes to transfer more bytes. Effects on latency and CPU
time, including their size and direction, are empirical results.

## Conditions and controls

| Family | Classical | ML-KEM hybrid | BIKE hybrid | HQC hybrid |
|---|---|---|---|---|
| X25519 | `x25519` | `X25519MLKEM768` | `x25519_bikel1` | `x25519_hqc1` |
| X448 | `x448` | `x448_mlkem768` | `x448_bikel3` | `x448_hqc3` |
| P-384 | `secp384r1` | `p384_mlkem768` | `p384_bikel3` | `p384_hqc3` |
| P-521 | `secp521r1` | `p521_mlkem1024` | `p521_bikel5` | `p521_hqc5` |

The primary comparison is each hybrid against the classical group of its
family. Families do not all use components of equal nominal strength, so state
the level of each component with the results. See
[ADR-0003](adr/ADR-0003-comparison-groups-and-measurement.md).

Every client offers exactly one group; the comparison server accepts all 16.
All conditions use the same build and OpenSSL configuration, with `default`
and `oqsprovider` active. Record which provider supplies each group. Reuse the
same demo certificate across conditions in a run. Keep its signature
algorithm, trust setup, TLS version, cipher suite, server behavior, hardware
and network constant. Use full handshakes over new TCP connections, with
session tickets, resumption and 0-RTT disabled. Verify the server's identity
using the lab trust material configured automatically by
[ADR-0002](adr/ADR-0002-tls-lab-stack-and-trust.md). Check the actual
negotiated group on every run.

Test hybrid-only and compatibility policies separately from this comparison:
the compatibility profile allows a different offered-group list and may
negotiate classically. Record the offered, expected and negotiated groups and
any `HelloRetryRequest` in policy tests.

## Measurement utility

A C program on `libssl`, [`tlsbench`](../src/cpp/tlsbench.c), run as server and
as client, takes the measurements and prints one JSON object per attempt:

- elapsed time with `CLOCK_MONOTONIC` around the client's `SSL_connect`;
- CPU time with `CLOCK_THREAD_CPUTIME_ID` around `SSL_connect` and
  `SSL_accept`, one connection at a time;
- bytes from the socket BIO counters at handshake completion, with tickets and
  read-ahead disabled;
- the negotiated group from the connection object.

`bench` uses one long-lived client process (`tlsbench worker`) for all attempts
of a run, so that first-use initialisation of libssl and the providers is paid
during warm-up. In a native pilot with 40 attempts per case, a new client
process per attempt raised median client CPU time by 40 to 66 % for `x25519`,
`X25519MLKEM768` and `p384_mlkem768`.

After the handshake, and outside every measured interval, the server sends its
CPU time and byte counts to the client over the connection, so each attempt
yields one row and a disagreement between endpoints is flagged.
TLS record bytes include the compatibility-mode `ChangeCipherSpec` records. A
message callback that detects `HelloRetryRequest` runs inside the client's
interval.

The lab test checks the byte counts of all 16 groups against a TCP relay that
parses the TLS records itself, and checks that an injected delay appears in
elapsed time and not in CPU time. The relay is not a packet capture: as a pilot
on 2026-12-29, a `tshark` capture of one handshake each with `x25519`,
`X25519MLKEM768`, `x25519_bikel1`, `secp384r1` and `p521_hqc5` gave the same
byte counts in both directions as `tlsbench`.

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
2. Run 1,000 measured attempts per condition: 16,000 measured handshakes and 80
   warm-ups per run, a few minutes. Each block holds one attempt of each of the
   16 conditions, in an order drawn from a recorded seed. One long run does not
   replace repeating it: make a reference run on at least three different days.
3. Keep failed attempts in the denominator. Report measured metrics for
   valid successful attempts and document any technical exclusion separately.
   Preserve slow or large observations that were validly measured.
4. Publish per-condition median and IQR, success counts and rates, and for each
   hybrid its paired difference from the classical group of its family (see
   [analysis](#analysis)), with the difference of medians beside it. Report null
   or negative differences and explain limits on generalization.

## Data and reproducibility

This builds the lab from the current commit, measures all groups and copies the
CSV and metadata to `benchmarks/results/`:

```bash
python benchmarks/scripts/run_benchmark.py
```

The script writes the commit into the images as a label and, before measuring,
checks it in the running containers. It stops if they differ or if the checkout
has uncommitted changes; `--allow-uncommitted` is for trial runs and is recorded.
The two runs of 2026-12-29 are older than this check.

`bench` keeps failed attempts as data. It exits with an error if some group has no
valid measurement, and so does the analysis.

The healthchecks make handshakes only until the services are ready. Afterwards
they start a process every 5 s to check that the ports listen, so for the
measurement the script stops the gateway and its backend and stretches the
server's check to once an hour. It then restores the lab.

Runs made before 2027-01-01 name the lab server `gateway`; it is now `tls-lab`
([ADR-0005](adr/ADR-0005-gateway.md#service-names)).

### Conditions of the machine

Core placement and power saving change the timings. Before a reference run:

- use AC power and a performance power plan, and close other work and
  containers;
- pin the server and the client to two different cores of the same kind, with
  `--server-cpus` and `--client-cpus`. On a CPU with performance and efficiency
  cores, take two performance cores and not two threads of one:
  `lscpu --extended` lists the core and the maximum frequency of each CPU;
- prefer Linux on the hardware. In a virtual machine, WSL2 included, a virtual
  CPU need not stay on one physical core, and the governor cannot be read.

```bash
python benchmarks/scripts/run_benchmark.py --server-cpus 0 --client-cpus 2
```

The metadata records the pinned CPUs, and the governor, power source, turbo and
core data that the host exposes, the other running containers, and any `--note`,
for example the Windows power plan. The report states what was not controlled.

Then summarise the newest run, or the CSV given as argument:

```bash
python benchmarks/scripts/analyze.py
```

It writes `summary.csv`, `report.md` and `chart.svg` next to the run. With
`--compare OTHER.csv` it also writes `repeatability.md`. The limits listed in
the report come from the metadata and do not replace your own review.

For a reference set of three runs, give the other two to `--compare`:

```bash
python benchmarks/scripts/analyze.py RUN1.csv --compare RUN2.csv RUN3.csv
```

It then puts the runs side by side, with the range of each paired difference.
It also says what differs between them in code, images, OpenSSL, CPU, protocol
or pinning, and whether any two started on the same UTC day. Quote the range
across the runs, not one run.

### Analysis

Warm-ups are left out. Failed attempts count in the success rate, and attempts
with a measurement issue give no metric values. Quartiles use linear
interpolation (`statistics.quantiles`, inclusive method).

Each block measures every group once, close in time, so the main estimate of the
cost of a hybrid is the **median of the per-block differences** from the
classical group of its family. A block in which either of the two has no valid
measurement is left out of that pair, and the number of pairs is reported. For
elapsed time, CPU time of both endpoints and total bytes, a 95 % percentile
bootstrap interval of that median is given (2,000 resamples of the blocks, fixed
seed). It treats blocks as independent and describes one run only.

The report also gives the difference and ratio of the two groups' medians, and
for elapsed time how it spreads: the share of attempts above 1.4 times the group
median, the drift between the two halves of the run, and CPU time over elapsed
time.

Protocol version 2 added the paired estimate and these variability figures. It
changes the analysis, not the measurement, and was applied to the runs of
2026-12-29, made with version 1. Version 3 raised the measured attempts from 100
to 1,000 and added the conditions of the machine; those runs predate it.

Save a tidy CSV with one row per attempt and a metadata file for each run.

| CSV fields | Content |
|---|---|
| `run_id`, `timestamp_utc`, `attempt_index`, `block`, `rep`, `warmup` | Link to run metadata, global execution order and warm-up marker. |
| `condition`, `family`, `provider`, `profile`, `group_offered`, `group_expected`, `group_negotiated` | Intended and observed TLS settings. Record no negotiated group when one is unavailable. |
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
