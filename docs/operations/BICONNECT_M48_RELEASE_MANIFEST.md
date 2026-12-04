# BiConnect M48 Release Manifest

**Evidence captured:** 2026-12-03  
**Source revision:** `b1091f150a261cfbb805df72d301af8a1c8fb343` (`master`)  
**Source status:** dirty; no commit or tag created

## Candidate identity

| Field | Value |
|---|---|
| Release | `biconnect-direct-adapter-0.1.1-node24` |
| Artifact | `deploy/artifacts/biconnect-direct-adapter-0.1.1-node24-m48-rc1.tar.gz` |
| SHA-256 | `0d19452f1a8d780c2037aa676d5cf1c8874e0e089452aa4ac8adc5aa39194f83` |
| Sidecar | `deploy/artifacts/biconnect-direct-adapter-0.1.1-node24-m48-rc1.tar.gz.sha256` — exact hash match |
| Runtime | Node.js `24.21.0` |
| Package lock SHA-256 | `5194ed1bff51e8262881bd47099544db531b96d0185d331566e63e0cf6f293d0` |
| Manifest file entries | 2,226 |
| Archive paths (files and directories) | 2,563 |
| Session/credential/SQLite path scan | 0 matches |

The candidate was built twice from identical inputs. Both archives were byte-identical and had the SHA-256 above. The package installation was also rehearsed offline. This establishes repeatability for the same working-tree inputs; it does not establish clean-commit provenance.

The candidate has the same `0.1.1-node24` release identity used by the M47 candidate; the VPS still points to `0.1.0-node24`. M48 did not change the adapter release version or install either candidate on the VPS.

## Dirty-source provenance

`git status --short` returned **409** path entries at the evidence capture point. Expanded status returned **893** file paths: 80 modified tracked paths and 813 untracked file paths. The working tree includes unrelated and pre-existing changes; they were not reverted or folded into this release.

The adapter artifact is not a full-repository snapshot and does not include M46.1 backend code. No commit, annotated tag, or clean release branch was created. A sanitized, temporary source copy was used for isolated test execution; no private WhatsApp session or production database was used.

## Source hashes

| Source path | SHA-256 |
|---|---|
| `whatsapp-direct-adapter/package.json` | `d9252932eb7fd70e04e4e5a84a2c0d394145096ebb481c29bc825db4c5d6131f` |
| `whatsapp-direct-adapter/package-lock.json` | `5194ed1bff51e8262881bd47099544db531b96d0185d331566e63e0cf6f293d0` |
| `whatsapp-direct-adapter/src/server.ts` | `085a6801db79e01adffe7d401442b609aa283d1383a7d84517e13b500c75d938` |
| `whatsapp-direct-adapter/src/index.ts` | `1237dd89cf6ef8fe14fc0667d16502627c64c994eb36489598c3d0a4d1e10326` |
| `backend/app/api/direct_adapter_webhook.py` | `35618441c4d6e565d0e5de4ca0d8e96b8fd08c1294d1c3ced0a4ed8c4da36f59` |
| `backend/app/domain/customer_store.py` | `15c29681a56fb66a7382605058231d325b6d8755c1a728dffaa73e3d6251fae1` |
| `backend/tests/test_m46_1_inbound_dedup.py` | `b681c2dd82b3205d53102d62b3feee848416618e5c639f79e417c99fec861966` |
| `deploy/scripts/backup_direct_adapter_session.sh` | `f012f3a3800dd9528b22680f5b5fc662f81aaeaf02ff4df0beb2950a631072c2` |
| `deploy/scripts/restore_direct_adapter_session.sh` | `0056c634b6bf0ff373aba5cd2951e5fb98bce65e3a27db64172677cfb283df64` |
| `deploy/scripts/install_direct_adapter_release.sh` | `e9300a57af9831c2a83ed812497a98182dde1185edc23bf13b997ce6a6a103e5` |
| `deploy/scripts/rollback_direct_adapter_release.sh` | `e48bd8a2271ce2935a81c015415c5f213649d8e24ac0634e6d1a6616fda51dd5` |

## Provenance limitations

- The artifact manifest and checksum prove the contents of the packaged adapter, not the identity or review status of the entire dirty repository.
- M46.1 backend files are present locally and validated, but the candidate archive contains only the adapter and the active VPS backend does not contain the M46.1 webhook.
- Reproducibility does not substitute for code review, a clean source revision, or operator approval.
- Do not transfer or install this candidate on the VPS based on this manifest alone.
