# BiConnect M56 — Local Release Candidate

**Evidence date:** 2026-12-03  
**Candidate:** `biconnect-direct-adapter-0.1.1-node24-m57-rc1`

| Evidence | Result |
|---|---|
| Node runtime | `24.21.0` |
| Runtime validation | PASS |
| Adapter tests | 57 passed, 0 failed, 0 skipped |
| Strict TypeScript build | PASS |
| Offline production dependency install | PASS; 98 packages installed, 0 vulnerabilities reported |
| Packaged mock startup/health/shutdown | PASS, 2 isolated cycles |
| Archive manifest integrity | PASS |
| Session/credential inclusion scan | No matches |
| SHA-256 | `3295a1a2b211ef6e43c712767320eb22a6aa791b1af570d89e56a0c619fec6b1` |
| Lockfile SHA-256 | `5194ed1bff51e8262881bd47099544db531b96d0185d331566e63e0cf6f293d0` |

Artifact: `../../deploy/artifacts/biconnect-direct-adapter-0.1.1-node24-m57-rc1.tar.gz`  
Checksum sidecar: `../../deploy/artifacts/biconnect-direct-adapter-0.1.1-node24-m57-rc1.tar.gz.sha256`

The candidate was built from a dirty working tree and is local-only. It does not contain M46.1 backend code, is not a clean-commit provenance artifact, and has not been installed on the VPS. Do not transfer or install it without the separate VPS approval gate.
