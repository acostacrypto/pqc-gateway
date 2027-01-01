# Repeatability of `20261229T090527.971377Z` in `20261229T092838.797724Z`

- Ranking of the groups by median elapsed time: same.
- Ranking of the groups by median TLS bytes: same.
- Median TLS bytes of every group: equal.
- Median elapsed time changed between -1.6% and +8.0%.
- Median CPU time changed between -1.7% and +7.5%.
- The IQR of the elapsed time grew in 12 of 16 groups.
- One-minute load average at start: 0.45 and 1.54.

| Group | Handshake ms, run 1 | run 2 | Change | Ratio to classical, run 1 | run 2 | Paired difference ms, run 1 | run 2 |
|---|---|---|---|---|---|---|---|
| `x25519` | 0.99 | 1.02 | +3.1% | — | — | — | — |
| `X25519MLKEM768` | 1.12 | 1.21 | +7.7% | 1.14× | 1.19× | +0.19 | +0.21 |
| `x25519_bikel1` | 3.41 | 3.39 | -0.6% | 3.45× | 3.33× | +2.40 | +2.41 |
| `x25519_hqc1` | 11.91 | 12.34 | +3.6% | 12.05× | 12.12× | +11.04 | +11.19 |
| `x448` | 1.48 | 1.49 | +0.6% | — | — | — | — |
| `x448_mlkem768` | 3.23 | 3.25 | +0.4% | 2.19× | 2.19× | +1.74 | +1.66 |
| `x448_bikel3` | 6.34 | 6.57 | +3.5% | 4.30× | 4.42× | +4.84 | +5.04 |
| `x448_hqc3` | 34.06 | 33.50 | -1.6% | 23.08× | 22.56× | +32.43 | +31.90 |
| `secp384r1` | 3.72 | 3.88 | +4.2% | — | — | — | — |
| `p384_mlkem768` | 8.31 | 8.97 | +8.0% | 2.23× | 2.32× | +4.43 | +4.83 |
| `p384_bikel3` | 11.70 | 11.77 | +0.6% | 3.15× | 3.04× | +7.63 | +7.61 |
| `p384_hqc3` | 38.55 | 39.23 | +1.8% | 10.36× | 10.12× | +34.51 | +35.19 |
| `secp521r1` | 7.51 | 7.61 | +1.4% | — | — | — | — |
| `p521_mlkem1024` | 13.19 | 13.77 | +4.4% | 1.76× | 1.81× | +5.32 | +5.87 |
| `p521_bikel5` | 20.80 | 21.44 | +3.1% | 2.77× | 2.82× | +13.00 | +13.46 |
| `p521_hqc5` | 86.50 | 86.14 | -0.4% | 11.52× | 11.32× | +78.17 | +77.65 |
