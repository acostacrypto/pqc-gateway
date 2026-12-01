# Integration tests

`test_compose_build.py` checks that the client build uses the gateway build
target as its base. It requires a Docker Compose CLI with `build --print`,
but does not require a Docker daemon or build any images.

Add these tests alongside the
[TLS lab](../../docs/architecture.md#target-1-reproducible-tls-lab):

- Verify authenticated TLS 1.3 with the actual negotiated `X25519` and
  `X25519MLKEM768` groups in the reference conditions.
- Verify that a hybrid-only policy rejects a client with no common group
  and that the lab client rejects a server with the wrong identity.
- Once compatibility is implemented, verify the documented outcome for
  classical and hybrid clients and record the negotiated group.
- When the gateway is added, verify that an authenticated connection
  returns a response from the synthetic backend.
