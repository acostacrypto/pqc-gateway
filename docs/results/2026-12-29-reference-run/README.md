# Reference run of 2026-12-29: classical and hybrid TLS 1.3 key exchange

Run `20261229T090527.971377Z`, Git revision `1f36628`, no uncommitted changes.
5 warm-ups and 100 measured attempts for each of 16 groups, interleaved.

**Machine:** Intel Core i7-1355U laptop, 12 logical CPUs, about 8 GB visible to
WSL2 (kernel 6.6.114.1), Docker 29.7.2. One-minute load average 0.45 at the
start and 0.75 at the end. OpenSSL 3.5.10, `liboqs` 0.16.0, `oqs-provider` 0.12.0
with the BIKE L1 patch of ADR-0003.

**Outcomes:** 1600 of 1600 measured attempts succeeded with the expected group.
No measurement issues and no `HelloRetryRequest`.

The per-attempt CSV and the metadata file are not versioned in this repository.
They are attached to the
[`bench-2026-12-29` release](https://github.com/acostacrypto/pqc-gateway/releases/tag/bench-2026-12-29).
To recompute the tables and the chart, download both into one directory and run
this from the repository root, with the path of the CSV:

```bash
python benchmarks/scripts/analyze.py 20261229T090527.971377Z.csv
```

SHA-256 of the two files:

```text
facf0eb52d9b239463f80c2490a99e8ed6de5f66b8e68aa640cb69b188cb6884  20261229T090527.971377Z.csv
5a51f2eb2ed7d796620ecac13923ca5911b80eb176be11af2f34a25477d8de6e  20261229T090527.971377Z.meta.json
```

The variability figures and the paired comparison below come from an exploratory
check that `analyze.py` does not perform.

## Medians

| Family | Group | Handshake ms | vs classical | CPU ms (both) | vs classical | TLS bytes | vs classical |
|---|---|---|---|---|---|---|---|
| X25519 | `x25519` | 0.99 | — | 1.02 | — | 1215 | — |
| X25519 | `X25519MLKEM768` | 1.12 | +0.14 (1.14×) | 1.17 | +0.15 (1.15×) | 3517 | +2302 (2.89×) |
| X25519 | `x25519_bikel1` | 3.41 | +2.42 (3.45×) | 3.45 | +2.43 (3.40×) | 4359 | +3144 (3.59×) |
| X25519 | `x25519_hqc1` | 11.91 | +10.92 (12.05×) | 12.12 | +11.11 (11.94×) | 7919 | +6704 (6.52×) |
| X448 | `x448` | 1.48 | — | 1.51 | — | 1301 | — |
| X448 | `x448_mlkem768` | 3.23 | +1.76 (2.19×) | 3.28 | +1.77 (2.17×) | 3565 | +2264 (2.74×) |
| X448 | `x448_bikel3` | 6.34 | +4.87 (4.30×) | 6.36 | +4.85 (4.20×) | 7491 | +6190 (5.76×) |
| X448 | `x448_hqc3` | 34.06 | +32.58 (23.08×) | 34.23 | +32.71 (22.61×) | 14785 | +13484 (11.36×) |
| P-384 | `secp384r1` | 3.72 | — | 3.72 | — | 1383 | — |
| P-384 | `p384_mlkem768` | 8.31 | +4.59 (2.23×) | 8.34 | +4.62 (2.24×) | 3647 | +2264 (2.64×) |
| P-384 | `p384_bikel3` | 11.70 | +7.98 (3.15×) | 11.77 | +8.05 (3.16×) | 7573 | +6190 (5.48×) |
| P-384 | `p384_hqc3` | 38.55 | +34.83 (10.36×) | 38.72 | +35.00 (10.41×) | 14867 | +13484 (10.75×) |
| P-521 | `secp521r1` | 7.51 | — | 7.52 | — | 1455 | — |
| P-521 | `p521_mlkem1024` | 13.19 | +5.68 (1.76×) | 13.23 | +5.71 (1.76×) | 4583 | +3128 (3.15×) |
| P-521 | `p521_bikel5` | 20.80 | +13.29 (2.77×) | 20.89 | +13.37 (2.78×) | 11723 | +10268 (8.06×) |
| P-521 | `p521_hqc5` | 86.50 | +78.99 (11.52×) | 86.73 | +79.20 (11.53×) | 23105 | +21650 (15.88×) |

![Medians by group](chart.svg)

IQR, per-endpoint CPU and bytes by direction are in [tables.md](tables.md).

## Findings

1. **Every hybrid cost more than the classical group of its family**, in bytes,
   CPU time and elapsed time.
2. **`X25519MLKEM768` was the cheapest hybrid by a wide margin:** +0.14 ms
   (1.14×; +0.19 ms in the second run) in median elapsed time and +2302 bytes (2.89×) over `x25519`.
3. **ML-KEM added the least in every family**, followed by BIKE and then HQC,
   for both time and bytes. `p521_hqc5` took 86.5 ms and 23 105 bytes, against
   7.5 ms and 1455 bytes for `secp521r1`.
4. **The ML-KEM overhead depends strongly on the implementation path.** It was
   0.14 ms for `X25519MLKEM768`, which runs in OpenSSL's `default` provider, and
   1.76 to 5.69 ms for the three ML-KEM hybrids that run in `oqsprovider`. This
   run cannot separate the effect of the provider from that of the classical
   curve, so it does not show that X448, P-384 or P-521 hybrids are inherently
   that much more expensive.
5. **Elapsed time was almost entirely CPU time** (CPU of both endpoints divided
   by elapsed time: 1.00 to 1.04). On a local network the cost measured here is
   computation, not transfer.
6. **Byte counts were stable**, varying by a few bytes at most, as expected from
   the variable length of the ECDSA signature. They depend much less on the
   machine than the timings do.

## Variability

In every group 7 to 26 % of attempts took more than 1.4 times the group median,
typically 1.6 to 2 times. Medians did not drift between the first and second
half of the run (ratio 0.95 to 1.06). This CPU mixes performance and efficiency
cores, and scheduling on either would explain two speed levels. Core placement
was not recorded, so this is a hypothesis. It widens the IQR, most visibly for
`x448_mlkem768`.

**Exploratory check, not part of the protocol:** comparing each hybrid with its
classical group inside the same block gave a positive median difference for all
12 hybrids. For `X25519MLKEM768` it was 0.19 ms (95 % bootstrap interval 0.15 to
0.24 ms, 82 of 100 blocks above zero).

## Repeatability

A second run, `20261229T092838.797724Z`, was made about 23 minutes after the first
on the same machine. It measured revision `73e1be6`; `src/`, `docker/` and
`benchmarks/` are identical to those of `1f36628`, and so is the `tlsbench`
binary. The images were rebuilt. All 1600 measured attempts succeeded, with no
measurement issues.

- The ranking of the 16 groups by median elapsed time and by median bytes was
  the same, and so were the byte medians.
- Median elapsed time changed between −1.6 % and +8.0 %, and median CPU time of
  both endpoints between −1.7 % and +7.5 %.
- All 12 hybrids cost more than their classical group again.
- The second run was noisier: the IQR grew in most groups. Its one-minute load
  average at the start was 1.54, against 0.45. The cause was not investigated.

For `X25519MLKEM768` over `x25519`, quote the range of the two runs: +0.14 to
+0.19 ms (1.14× to 1.19×).

| Group | Handshake ms, run 1 | run 2 | Change | Ratio to classical, run 1 | run 2 |
|---|---|---|---|---|---|
| `x25519` | 0.99 | 1.02 | +3.1 % | — | — |
| `X25519MLKEM768` | 1.12 | 1.21 | +7.7 % | 1.14× | 1.19× |
| `x25519_bikel1` | 3.41 | 3.39 | -0.6 % | 3.45× | 3.33× |
| `x25519_hqc1` | 11.91 | 12.34 | +3.6 % | 12.05× | 12.12× |
| `x448` | 1.48 | 1.49 | +0.6 % | — | — |
| `x448_mlkem768` | 3.23 | 3.25 | +0.4 % | 2.19× | 2.19× |
| `x448_bikel3` | 6.34 | 6.57 | +3.5 % | 4.30× | 4.42× |
| `x448_hqc3` | 34.06 | 33.50 | -1.6 % | 23.08× | 22.56× |
| `secp384r1` | 3.72 | 3.88 | +4.2 % | — | — |
| `p384_mlkem768` | 8.31 | 8.97 | +8.0 % | 2.23× | 2.32× |
| `p384_bikel3` | 11.70 | 11.77 | +0.6 % | 3.15× | 3.04× |
| `p384_hqc3` | 38.55 | 39.23 | +1.8 % | 10.36× | 10.12× |
| `secp521r1` | 7.51 | 7.61 | +1.4 % | — | — |
| `p521_mlkem1024` | 13.19 | 13.77 | +4.4 % | 1.76× | 1.81× |
| `p521_bikel5` | 20.80 | 21.44 | +3.1 % | 2.77× | 2.82× |
| `p521_hqc5` | 86.50 | 86.14 | -0.4 % | 11.52× | 11.32× |

The data of the second run is in the
[`bench-2026-12-29-r2` release](https://github.com/acostacrypto/pqc-gateway/releases/tag/bench-2026-12-29-r2).

```text
c6702a967da46fd5b6736003b709c93bdd970b0de2e9197070052f06e52f987d  20261229T092838.797724Z.csv
ff97f705a4d1fe03df9f836f6eefe2e74708c7a26de7cc04e04b5fd781340770  20261229T092838.797724Z.meta.json
```

## Limits of validity

- The Git revisions of both runs are those of the checkout. The metadata does not
  prove that the images were built from them; later runs check it.
- Two runs on one machine on the same day. They show short-term stability, not
  that another day or machine gives the same figures.
- A laptop under WSL2: virtualisation, frequency scaling, power settings and
  core placement were not controlled or recorded.
- Containers on a local bridge: no latency, loss or bandwidth limit. Larger
  handshakes may cost more on a real network; several hybrid ClientHello
  messages are likely to need more than one TCP segment, and this run does not
  measure that effect.
- The groups do not all have equal strength: `bikel1` and `hqc1` are NIST
  category 1, `mlkem1024`, `bikel5` and `hqc5` category 5, the rest category 3.
- Differences between algorithms are mixed with differences between
  implementations. These are experimental libraries.
- Authentication is classical (ECDSA P-256) in every condition.
