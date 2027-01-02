# Changelog

No version has been tagged or released. Published benchmark data is listed in
[`docs/results/`](docs/results/README.md). Numbers refer to pull requests.

## 0.1.0 (unreleased)

### Lab and gateway

- TLS 1.3 lab built from pinned OpenSSL, `liboqs` and `oqs-provider` sources,
  with generated demo certificates and 16 comparison groups (#3 to #6).
- Rejection of classical clients by hybrid-only profiles, and verification of
  the server's identity (#5).
- Four TLS policy profiles (#12).
- Minimal nginx gateway with a synthetic backend (#13).
- Unprivileged containers without capabilities and with read-only root (#23).
- **Renamed services:** the lab server is `tls-lab` and the proxy `gateway`
  (#25). Remove a lab started with the old names as
  [ADR-0005](docs/adr/ADR-0005-gateway.md#service-names) describes.

### Measurement

- `tlsbench`, a C utility that measures one handshake, and `bench`, which
  compares the groups in interleaved blocks (#7, #8).
- Reference run of 2026-12-29 and its repetition (#9 to #11).
- Protocol 2: paired differences block by block (#19).
- Protocol 3: 1,000 measured attempts per group, CPU pinning and recorded
  machine conditions (#21).
- Comparison of three or more runs, with the differences between their
  conditions.
- An unmeasured group is named instead of crashing the comparison (#26).

### Supply chain and quality

- CI that runs the lab, blocks on vulnerabilities and completes the SBOM (#14).
- Actions and scanners pinned by commit or digest, Dependabot (#15, #16, #22).
- Release workflow that publishes a tested, scanned and signed image for a
  version tag.
- Tests of the benchmark data, the client checks and the security controls
  (#17, #18).

### Documentation and licensing

- Experimental scope and methodology (#1, #2, #20).
- Benchmark data under CC BY 4.0 (#24).
- Reproduction guide and negotiation evidence.
