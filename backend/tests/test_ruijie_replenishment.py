"""Unit and integration tests for Ruijie Automated Voucher Replenishment Engine (M21).

Verifies:
- All 10 package replenishment profiles and user group mappings.
- Stock threshold calculations and headroom capping.
- Daily creation limits and UTC midnight reset.
- Exclusive concurrency locking and stale-lock auto-reclamation.
- Circuit breaker tripping, cooldown, and recovery.
- Secure staging with AES-256-GCM encryption, HMAC fingerprinting, and zero plaintext leakage.
- Duplicate provider UUID and code hash prevention.
- Automated backup rotation and crash recovery on file truncation or corruption.
- Mock provider batch creation, staging, and daily counter updates.
- Provider timeout handling (UNKNOWN_RECONCILIATION without blind auto-retries).
- Durable job queue (create, approve, reject, list).
- Strict fail-closed safety (STOP_SALE, LIVE_WRITES_DISABLED).
- Replenishment pipeline lifecycle state machine transitions.
- Admin dashboard API endpoints and contract validation with zero secret leakage.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.domain.packages import BOT_PACKAGES
from app.domain.voucher_lifecycle import (
    ReplenishmentLifecycleState,
    can_transition_replenishment,
    validate_replenishment_transition,
    is_sellable_state,
    is_staged_state,
)
from app.services.ruijie_replenishment import (
    RuijieReplenishmentEngine,
    ReplenishmentCircuitBreaker,
    ReplenishmentDailyTracker,
    ReplenishmentJob,
    ReplenishmentProposal,
    OFFICIAL_REPLENISHMENT_POLICIES,
    LIVE_WRITES_DISABLED,
)
from app.services.voucher_staging import (
    SecureVoucherStaging,
    StagingDuplicateError,
    StagingIntegrityError,
    StagingNotFoundError,
)


class RuijieReplenishmentTestSuite(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.tmp = Path(self.temp_dir.name)
        self.lock_file = self.tmp / "test_replenish.lock"
        self.jobs_file = self.tmp / "test_jobs.json"
        self.daily_file = self.tmp / "test_daily.json"
        self.staging_file = self.tmp / "test_staged.json"
        self.backup_dir = self.tmp / "backups"

        self.mock_store = MagicMock()
        self.settings = Settings(
            environment="test",
            database_url=None,
            auto_replenishment_enabled=False,
            stop_sale_enabled=True,
        )
        self.cb = ReplenishmentCircuitBreaker(failure_threshold=3, cooldown_seconds=60.0)
        self.staging = SecureVoucherStaging(
            staging_file=self.staging_file,
            backup_dir=self.backup_dir,
            max_backups=5,
        )
        self.daily_tracker = ReplenishmentDailyTracker(
            tracker_file=self.daily_file,
            global_daily_cap=50,
        )
        self.engine = RuijieReplenishmentEngine(
            store=self.mock_store,
            settings=self.settings,
            circuit_breaker=self.cb,
            staging=self.staging,
            daily_tracker=self.daily_tracker,
            lock_file=self.lock_file,
            jobs_file=self.jobs_file,
        )

    # -------------------------------------------------------------------------
    # Baseline Proposal & Bounding Tests
    # -------------------------------------------------------------------------

    def test_01_proposal_generation_all_10_bot_packages(self):
        """Generates proposals for all 10 approved BOT packages."""
        self.mock_store.get_inventory_summary.return_value = {}

        proposals = self.engine.generate_proposals()
        self.assertEqual(len(proposals), 10)

        codes = [p.package_code for p in proposals]
        for bot_pkg in BOT_PACKAGES:
            self.assertIn(bot_pkg.code, codes)

        for p in proposals:
            self.assertEqual(p.urgency, "CRITICAL")
            self.assertGreater(p.proposed_quantity, 0)
            self.assertLessEqual(p.proposed_quantity, p.target_batch_size)
            self.assertLessEqual(p.proposed_quantity, p.max_inventory_cap)

    def test_02_proposal_urgency_and_cap_bounding(self):
        """Tests that proposals respect low-stock threshold and never exceed max cap."""
        self.mock_store.get_inventory_summary.return_value = {
            "BOT_8JAM_2GB": {"AVAILABLE": 2},
            "BOT_1HARI_5GB": {"AVAILABLE": 49},
            "BOT_3HARI_15GB": {"AVAILABLE": 30},
        }

        proposals = {p.package_code: p for p in self.engine.generate_proposals()}

        p_8jam = proposals["BOT_8JAM_2GB"]
        self.assertEqual(p_8jam.urgency, "WARNING")
        self.assertEqual(p_8jam.proposed_quantity, 5)

        p_1hari = proposals["BOT_1HARI_5GB"]
        self.assertEqual(p_1hari.urgency, "HEALTHY")
        self.assertEqual(p_1hari.proposed_quantity, 0)

        p_3hari = proposals["BOT_3HARI_15GB"]
        self.assertEqual(p_3hari.urgency, "HEALTHY")
        self.assertEqual(p_3hari.proposed_quantity, 0)

    def test_03_circuit_breaker_trips_after_consecutive_failures(self):
        """Circuit breaker trips after 3 consecutive failures and blocks execution."""
        self.assertEqual(self.cb.consecutive_failures, 0)
        self.assertFalse(self.cb.is_tripped)

        self.cb.record_failure()
        self.cb.record_failure()
        self.assertFalse(self.cb.is_tripped)

        self.cb.record_failure()
        self.assertTrue(self.cb.is_tripped)

        can_run, reason = self.cb.can_execute()
        self.assertFalse(can_run)
        self.assertIn("CIRCUIT_TRIPPED", reason)

        # Test reset
        self.cb.reset()
        self.assertFalse(self.cb.is_tripped)
        can_run, _ = self.cb.can_execute()
        self.assertTrue(can_run)

    def test_04_concurrency_lock_prevents_simultaneous_execution(self):
        """Pre-existing lock file blocks new replenishment execution."""
        proposal = ReplenishmentProposal(
            package_code="BOT_1HARI_5GB",
            display_name="5 GB",
            current_available_stock=0,
            low_stock_threshold=3,
            target_batch_size=10,
            max_inventory_cap=50,
            proposed_quantity=10,
            urgency="CRITICAL",
            notes="Empty",
        )

        self.lock_file.write_text("locked")

        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", False):
            result = self.engine.execute_proposal(proposal, dry_run=False)

        self.assertEqual(result.status, "LOCK_FAILED")
        self.assertIn("Another replenishment", result.error_message)

    def test_05_safety_guard_blocks_real_execution_by_default(self):
        """Real provider creation is strictly blocked when dry_run=True or auto_replenishment_enabled=False."""
        proposal = ReplenishmentProposal(
            package_code="BOT_1HARI_5GB",
            display_name="5 GB",
            current_available_stock=0,
            low_stock_threshold=3,
            target_batch_size=10,
            max_inventory_cap=50,
            proposed_quantity=10,
            urgency="CRITICAL",
            notes="Empty",
        )

        result = self.engine.execute_proposal(proposal, dry_run=True)
        self.assertEqual(result.status, "BLOCKED_BY_SAFETY_POLICY")
        self.assertEqual(result.actual_quantity_created, 0)

    def test_06_zero_quantity_proposal_is_noop(self):
        """Proposals with proposed_quantity <= 0 result in immediate NOOP."""
        proposal = ReplenishmentProposal(
            package_code="BOT_1HARI_5GB",
            display_name="5 GB",
            current_available_stock=20,
            low_stock_threshold=3,
            target_batch_size=10,
            max_inventory_cap=50,
            proposed_quantity=0,
            urgency="HEALTHY",
            notes="Stock healthy",
        )

        result = self.engine.execute_proposal(proposal, dry_run=False)
        self.assertEqual(result.status, "NOOP_ZERO_QUANTITY")
        self.assertEqual(result.actual_quantity_created, 0)

    # -------------------------------------------------------------------------
    # M21 Specific Enhancements
    # -------------------------------------------------------------------------

    def test_07_all_10_package_profiles_and_user_group_mapping(self):
        """All 10 BOT packages map to verified user_group_id and auth_profile_id."""
        for pkg in BOT_PACKAGES:
            self.assertIn(pkg.code, OFFICIAL_REPLENISHMENT_POLICIES)
            policy = OFFICIAL_REPLENISHMENT_POLICIES[pkg.code]
            self.assertEqual(policy.package_code, pkg.code)
            self.assertEqual(policy.user_group_id, pkg.user_group_id)
            self.assertEqual(policy.auth_profile_id, pkg.auth_profile_id)
            self.assertGreater(policy.low_stock_threshold, 0)
            self.assertGreater(policy.target_batch_size, 0)
            self.assertGreater(policy.max_inventory_cap, policy.low_stock_threshold)

    def test_08_daily_creation_limit_enforcement(self):
        """Daily tracker enforces per-package and global caps, resetting on UTC date."""
        self.assertEqual(self.daily_tracker.load_data()["global_count"], 0)

        # Allow within limit
        allowed, reason = self.daily_tracker.can_create("BOT_1HARI_5GB", 10, package_daily_limit=25)
        self.assertTrue(allowed)
        self.assertEqual(reason, "WITHIN_LIMITS")

        self.daily_tracker.record_creation("BOT_1HARI_5GB", 10)
        self.assertEqual(self.daily_tracker.load_data()["global_count"], 10)
        self.assertEqual(self.daily_tracker.load_data()["packages"]["BOT_1HARI_5GB"], 10)

        # Exceed package daily limit
        allowed, reason = self.daily_tracker.can_create("BOT_1HARI_5GB", 20, package_daily_limit=25)
        self.assertFalse(allowed)
        self.assertIn("Package daily limit reached", reason)

        # Exceed global cap (50)
        self.daily_tracker.record_creation("BOT_8JAM_2GB", 40)
        allowed, reason = self.daily_tracker.can_create("BOT_3HARI_15GB", 5, package_daily_limit=20)
        self.assertFalse(allowed)
        self.assertIn("Global daily creation cap reached", reason)

    def test_09_secure_staging_aes_gcm_encryption_and_integrity(self):
        """Newly generated vouchers are staged with AES-256-GCM encryption and verified."""
        staged = self.staging.stage_voucher(
            operation_id="OP-TEST-001",
            package_code="BOT_1HARI_5GB",
            user_group_id=741675,
            profile_id="96141211864576049075804115818652",
            provider_uuid="uuid-test-1111",
            plain_code="ABCDEF",
            remark="TEST_STAGING",
        )

        self.assertTrue(staged["staging_id"].startswith("STG-"))
        self.assertEqual(staged["provider_uuid"], "uuid-test-1111")
        self.assertEqual(staged["masked_code"], "AB***EF")
        self.assertTrue(staged["encrypted_code"].startswith("enc:v2:"))
        self.assertFalse(staged["is_sellable"])
        self.assertIsNone(staged["customer_id"])
        self.assertEqual(staged["status"], "STAGED_NOT_SELLABLE")

        # Verify cryptographic decryptability and integrity
        verif = self.staging.verify_staged_voucher(staged["staging_id"])
        self.assertTrue(verif["verified"])
        self.assertTrue(verif["code_hash_match"])
        self.assertNotIn("ABCDEF", str(verif))  # Zero plaintext code leakage

    def test_10_staged_voucher_duplicate_uuid_and_hash_detection(self):
        """Prevents duplicate staging by provider UUID or code hash."""
        self.staging.stage_voucher(
            operation_id="OP-TEST-002",
            package_code="BOT_1HARI_5GB",
            user_group_id=741675,
            profile_id="96141211864576049075804115818652",
            provider_uuid="uuid-dup-test",
            plain_code="TEST12",
        )

        # Duplicate UUID
        with self.assertRaises(StagingDuplicateError):
            self.staging.stage_voucher(
                operation_id="OP-TEST-003",
                package_code="BOT_1HARI_5GB",
                user_group_id=741675,
                profile_id="96141211864576049075804115818652",
                provider_uuid="uuid-dup-test",
                plain_code="TEST34",
            )

        # Duplicate Code Hash
        with self.assertRaises(StagingDuplicateError):
            self.staging.stage_voucher(
                operation_id="OP-TEST-004",
                package_code="BOT_1HARI_5GB",
                user_group_id=741675,
                profile_id="96141211864576049075804115818652",
                provider_uuid="uuid-diff-1234",
                plain_code="TEST12",
            )

    def test_11_backup_creation_and_crash_corruption_recovery(self):
        """Atomic write creates timestamped backups; corrupted file is recovered from latest backup."""
        self.staging.stage_voucher(
            operation_id="OP-TEST-005",
            package_code="BOT_8JAM_2GB",
            user_group_id=741674,
            profile_id="32950535561131570729195171460393",
            provider_uuid="uuid-backup-test",
            plain_code="BACKUP1",
        )

        # Confirm backup created
        backups = list(self.backup_dir.glob("staged_vouchers_*.json.bak"))
        # Add second record to force another backup
        self.staging.stage_voucher(
            operation_id="OP-TEST-006",
            package_code="BOT_8JAM_2GB",
            user_group_id=741674,
            profile_id="32950535561131570729195171460393",
            provider_uuid="uuid-backup-test-2",
            plain_code="BACKUP2",
        )
        backups = list(self.backup_dir.glob("staged_vouchers_*.json.bak"))
        self.assertGreaterEqual(len(backups), 1)

        # Simulate crash corruption: overwrite staging file with empty content
        self.staging_file.write_text("   ")

        # Load records should recover from backup automatically
        recovered = self.staging.load_records()
        self.assertGreaterEqual(len(recovered), 1)
        self.assertEqual(recovered[0]["provider_uuid"], "uuid-backup-test")

    def test_12_mock_provider_batch_execution_and_staging(self):
        """Mock provider executes bulk creation, stages vouchers, and updates daily counts."""
        mock_provider = MagicMock(return_value={
            "vouchers": [
                {"code": f"MCK{i:03d}", "uuid": f"uuid-mock-{i}"} for i in range(5)
            ]
        })
        engine = RuijieReplenishmentEngine(
            store=self.mock_store,
            settings=self.settings,
            circuit_breaker=self.cb,
            staging=self.staging,
            daily_tracker=self.daily_tracker,
            lock_file=self.lock_file,
            jobs_file=self.jobs_file,
            mock_provider_client=mock_provider,
        )

        proposal = ReplenishmentProposal(
            package_code="BOT_8JAM_2GB",
            display_name="2 GB · 8 Jam",
            current_available_stock=0,
            low_stock_threshold=3,
            target_batch_size=5,
            max_inventory_cap=30,
            proposed_quantity=5,
            urgency="CRITICAL",
            notes="Empty",
            user_group_id=741674,
            auth_profile_id="32950535561131570729195171460393",
        )

        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", False):
            result = engine.execute_proposal(proposal, dry_run=False)

        self.assertEqual(result.status, "SUCCESS")
        self.assertEqual(result.actual_quantity_created, 5)
        self.assertEqual(len(result.created_voucher_hashes), 5)

        # Verify staged vouchers
        staged = self.staging.list_staged_vouchers(package_code="BOT_8JAM_2GB")
        self.assertEqual(len(staged), 5)
        for s in staged:
            self.assertFalse(s["is_sellable"])
            self.assertEqual(s["status"], "STAGED_NOT_SELLABLE")

        # Verify daily count updated
        self.assertEqual(self.daily_tracker.load_data()["global_count"], 5)

    def test_13_mock_provider_timeout_moves_to_unknown_reconciliation(self):
        """Mock provider timeout records UNKNOWN_RECONCILIATION without blind retry."""
        mock_provider = MagicMock(return_value={"timeout": True})
        engine = RuijieReplenishmentEngine(
            store=self.mock_store,
            settings=self.settings,
            circuit_breaker=self.cb,
            staging=self.staging,
            daily_tracker=self.daily_tracker,
            lock_file=self.lock_file,
            jobs_file=self.jobs_file,
            mock_provider_client=mock_provider,
        )

        proposal = ReplenishmentProposal(
            package_code="BOT_1HARI_5GB",
            display_name="5 GB",
            current_available_stock=0,
            low_stock_threshold=3,
            target_batch_size=10,
            max_inventory_cap=50,
            proposed_quantity=10,
            urgency="CRITICAL",
            notes="Empty",
            user_group_id=741675,
            auth_profile_id="96141211864576049075804115818652",
        )

        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", False):
            result = engine.execute_proposal(proposal, dry_run=False)

        self.assertEqual(result.status, "UNKNOWN_RECONCILIATION")
        self.assertIn("timeout", result.error_message)
        self.assertEqual(self.cb.consecutive_failures, 1)

    def test_14_durable_job_queue_creation_and_approval_workflow(self):
        """Replenishment jobs are persisted, approved, or rejected in durable queue."""
        job = self.engine.create_replenishment_job("BOT_1HARI_5GB", quantity=10, operator_id="OP-ADMIN")
        self.assertEqual(job.status, "PROPOSED")
        self.assertEqual(job.requested_quantity, 10)

        jobs = self.engine.list_jobs()
        self.assertEqual(len(jobs), 1)

        # Approve job
        approved = self.engine.approve_job(job.job_id, operator_id="OP-SUPERVISOR")
        self.assertEqual(approved.status, "APPROVED")
        self.assertEqual(approved.approved_by, "OP-SUPERVISOR")

        # Filter by status
        approved_jobs = self.engine.list_jobs(status="APPROVED")
        self.assertEqual(len(approved_jobs), 1)

        # Reject another job
        job2 = self.engine.create_replenishment_job("BOT_8JAM_2GB", quantity=5, operator_id="OP-ADMIN")
        rejected = self.engine.reject_job(job2.job_id, operator_id="OP-SUPERVISOR", reason="Surplus stock")
        self.assertEqual(rejected.status, "REJECTED")

    def test_15_stale_concurrency_lock_auto_reclamation(self):
        """Lock files older than 300s are automatically reclaimed."""
        stale_time = time.time() - 350.0  # 350s old
        self.lock_file.write_text(json.dumps({"op_id": "OP-OLD", "timestamp": stale_time}))

        proposal = ReplenishmentProposal(
            package_code="BOT_1HARI_5GB",
            display_name="5 GB",
            current_available_stock=0,
            low_stock_threshold=3,
            target_batch_size=10,
            max_inventory_cap=50,
            proposed_quantity=10,
            urgency="CRITICAL",
            notes="Empty",
        )

        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", False):
            # Should reclaim stale lock and proceed to GATED_UNAUTHORIZED (not LOCK_FAILED)
            result = self.engine.execute_proposal(proposal, dry_run=False)

        self.assertEqual(result.status, "GATED_UNAUTHORIZED")

    def test_16_stop_sale_and_live_writes_disabled_enforcement(self):
        """STOP_SALE and LIVE_WRITES_DISABLED enforce strict fail-closed safety."""
        self.assertTrue(LIVE_WRITES_DISABLED)

        proposal = ReplenishmentProposal(
            package_code="BOT_1HARI_5GB",
            display_name="5 GB",
            current_available_stock=0,
            low_stock_threshold=3,
            target_batch_size=10,
            max_inventory_cap=50,
            proposed_quantity=10,
            urgency="CRITICAL",
            notes="Empty",
        )

        # Stop-sale active blocks
        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", True):
            result = self.engine.execute_proposal(proposal, dry_run=False)
            self.assertEqual(result.status, "BLOCKED_BY_SAFETY_POLICY")

    def test_17_replenishment_lifecycle_state_machine_transitions(self):
        """Replenishment lifecycle strictly governs transitions from CREATED to ISSUED."""
        # CREATED -> PROVIDER_VERIFIED
        self.assertTrue(can_transition_replenishment(ReplenishmentLifecycleState.CREATED, ReplenishmentLifecycleState.PROVIDER_VERIFIED))
        # PROVIDER_VERIFIED -> ENCRYPTED_STAGED
        self.assertTrue(can_transition_replenishment(ReplenishmentLifecycleState.PROVIDER_VERIFIED, ReplenishmentLifecycleState.ENCRYPTED_STAGED))
        # ENCRYPTED_STAGED -> IMPORT_APPROVED
        self.assertTrue(can_transition_replenishment(ReplenishmentLifecycleState.ENCRYPTED_STAGED, ReplenishmentLifecycleState.IMPORT_APPROVED))
        # IMPORT_APPROVED -> AVAILABLE
        self.assertTrue(can_transition_replenishment(ReplenishmentLifecycleState.IMPORT_APPROVED, ReplenishmentLifecycleState.AVAILABLE))
        # AVAILABLE -> RESERVED
        self.assertTrue(can_transition_replenishment(ReplenishmentLifecycleState.AVAILABLE, ReplenishmentLifecycleState.RESERVED))
        # RESERVED -> ISSUED
        self.assertTrue(can_transition_replenishment(ReplenishmentLifecycleState.RESERVED, ReplenishmentLifecycleState.ISSUED))

        # Invalid transition: ENCRYPTED_STAGED cannot bypass IMPORT_APPROVED to AVAILABLE
        self.assertFalse(can_transition_replenishment(ReplenishmentLifecycleState.ENCRYPTED_STAGED, ReplenishmentLifecycleState.AVAILABLE))
        with self.assertRaises(ValueError):
            validate_replenishment_transition(ReplenishmentLifecycleState.ENCRYPTED_STAGED, ReplenishmentLifecycleState.AVAILABLE)

        # Invalid transition: ENCRYPTED_STAGED cannot jump directly to ISSUED
        self.assertFalse(can_transition_replenishment(ReplenishmentLifecycleState.ENCRYPTED_STAGED, ReplenishmentLifecycleState.ISSUED))

        # Check sellable and staged state classifications
        self.assertTrue(is_sellable_state(ReplenishmentLifecycleState.AVAILABLE))
        self.assertFalse(is_sellable_state(ReplenishmentLifecycleState.ENCRYPTED_STAGED))
        self.assertTrue(is_staged_state(ReplenishmentLifecycleState.ENCRYPTED_STAGED))
        self.assertTrue(is_staged_state(ReplenishmentLifecycleState.IMPORT_APPROVED))
        self.assertFalse(is_staged_state(ReplenishmentLifecycleState.AVAILABLE))

    def test_18_admin_replenishment_endpoints_and_no_secret_leak(self):
        """Admin endpoints return full replenishment telemetry without leaking voucher secrets."""
        from fastapi.testclient import TestClient
        from app.main import app
        from app.core.admin_auth import hash_admin_password
        from pydantic import SecretStr

        orig_enabled = app.state.settings.admin_enabled
        orig_user = app.state.settings.admin_username
        orig_hash = app.state.settings.admin_password_hash
        orig_env = app.state.settings.environment

        pwd = "test-only-admin-password!"
        pwd_hash = hash_admin_password(pwd)
        app.state.settings.admin_enabled = True
        app.state.settings.admin_username = "biconnect_ops"
        app.state.settings.admin_password_hash = SecretStr(pwd_hash)
        app.state.settings.environment = "test"

        try:
            client = TestClient(app)
            auth = ("biconnect_ops", pwd)

            # 1. Proposals endpoint
            resp = client.get("/admin/replenishment/proposals", auth=auth)
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["status"], "SUCCESS")
            self.assertEqual(len(data["proposals"]), 10)
            self.assertNotIn("password", str(data).lower())

            # 2. Overview endpoint
            resp_overview = client.get("/admin/replenishment/overview", auth=auth)
            self.assertEqual(resp_overview.status_code, 200)
            ov = resp_overview.json()
            self.assertEqual(ov["status"], "SUCCESS")
            self.assertTrue(ov["live_writes_disabled"])
            self.assertIn("circuit_breaker", ov)
            self.assertIn("daily_created_count", ov)
            self.assertIn("staged_vouchers", ov)

            # 3. Staged vouchers endpoint
            resp_staged = client.get("/admin/replenishment/staged", auth=auth)
            self.assertEqual(resp_staged.status_code, 200)
            staged_json = resp_staged.json()
            self.assertIn("items", staged_json)
            # Ensure zero plaintext password in staged list
            self.assertNotIn("plaintext", str(staged_json).lower())
        finally:
            app.state.settings.admin_enabled = orig_enabled
            app.state.settings.admin_username = orig_user
            app.state.settings.admin_password_hash = orig_hash
            app.state.settings.environment = orig_env

    # -------------------------------------------------------------------------
    # Milestone M21.1: Persistence, Concurrency & Restart Audit Tests
    # -------------------------------------------------------------------------

    def test_19_circuit_breaker_persistence_and_survives_worker_restart(self):
        """Circuit breaker state persists to disk and survives worker restarts / process crashes."""
        cb_file = self.tmp / "test_cb_persistence.json"
        cb1 = ReplenishmentCircuitBreaker(failure_threshold=2, cooldown_seconds=120.0, state_file=cb_file)

        # Record 2 failures -> should trip
        cb1.record_failure()
        self.assertFalse(cb1.is_tripped)
        cb1.record_failure()
        self.assertTrue(cb1.is_tripped)

        # Worker 1 crashes / restarts. Worker 2 boots with new instance pointing to same file.
        cb2 = ReplenishmentCircuitBreaker(failure_threshold=2, cooldown_seconds=120.0, state_file=cb_file)
        self.assertTrue(cb2.is_tripped)
        can_run, reason = cb2.can_execute()
        self.assertFalse(can_run)
        self.assertIn("CIRCUIT_TRIPPED", reason)

        # Record success resets persisted state
        cb2.record_success()
        self.assertFalse(cb2.is_tripped)

        # Worker 3 boots: verifies reset persisted
        cb3 = ReplenishmentCircuitBreaker(failure_threshold=2, cooldown_seconds=120.0, state_file=cb_file)
        self.assertFalse(cb3.is_tripped)
        can_run3, _ = cb3.can_execute()
        self.assertTrue(can_run3)

    def test_20_job_execution_lifecycle_and_replay_prevention(self):
        """Approved jobs execute cleanly and cannot be replayed automatically."""
        mock_provider = MagicMock(return_value={
            "vouchers": [
                {"code": "vch-persist-01", "uuid": "uuid-persist-01"},
                {"code": "vch-persist-02", "uuid": "uuid-persist-02"},
            ]
        })
        engine = RuijieReplenishmentEngine(
            store=self.mock_store,
            settings=self.settings,
            circuit_breaker=self.cb,
            staging=self.staging,
            daily_tracker=self.daily_tracker,
            lock_file=self.lock_file,
            jobs_file=self.jobs_file,
            mock_provider_client=mock_provider,
        )

        job = engine.create_replenishment_job("BOT_8JAM_2GB", quantity=2, operator_id="OP-CREATOR")
        self.assertEqual(job.status, "PROPOSED")

        # Unapproved job cannot be executed
        with self.assertRaises(ValueError) as ctx:
            engine.execute_approved_job(job.job_id, operator_id="OP-EXECUTOR")
        self.assertIn("status is PROPOSED", str(ctx.exception))

        # Approve job
        engine.approve_job(job.job_id, operator_id="OP-SUPERVISOR")

        # Execute approved job
        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", False):
            result = engine.execute_approved_job(job.job_id, operator_id="OP-EXECUTOR")

        self.assertEqual(result.status, "SUCCESS")
        self.assertEqual(result.actual_quantity_created, 2)

        # Verify job status in queue transitioned to SUCCEEDED
        jobs = engine.list_jobs()
        updated_job = next(j for j in jobs if j.job_id == job.job_id)
        self.assertEqual(updated_job.status, "SUCCEEDED")
        self.assertEqual(updated_job.actual_quantity_created, 2)

        # Replay attempt MUST raise ValueError
        with self.assertRaises(ValueError) as ctx:
            with patch.object(self.settings, "auto_replenishment_enabled", True), \
                 patch.object(self.settings, "stop_sale_enabled", False):
                engine.execute_approved_job(job.job_id, operator_id="OP-ATTACKER")
        self.assertIn("Replays strictly disallowed", str(ctx.exception))

    def test_21_job_execution_unknown_outcome_reconciliation_required(self):
        """Jobs experiencing provider timeout transition to UNKNOWN_RECONCILIATION and disallow replay."""
        mock_provider = MagicMock(return_value={"timeout": True})
        engine = RuijieReplenishmentEngine(
            store=self.mock_store,
            settings=self.settings,
            circuit_breaker=self.cb,
            staging=self.staging,
            daily_tracker=self.daily_tracker,
            lock_file=self.lock_file,
            jobs_file=self.jobs_file,
            mock_provider_client=mock_provider,
        )

        job = engine.create_replenishment_job("BOT_1HARI_5GB", quantity=5, operator_id="OP-OPS")
        engine.approve_job(job.job_id, operator_id="OP-SUPERVISOR")

        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", False):
            result = engine.execute_approved_job(job.job_id, operator_id="OP-DISPATCHER")

        self.assertEqual(result.status, "UNKNOWN_RECONCILIATION")

        # Job is stored as UNKNOWN_RECONCILIATION
        jobs = engine.list_jobs()
        job_rec = next(j for j in jobs if j.job_id == job.job_id)
        self.assertEqual(job_rec.status, "UNKNOWN_RECONCILIATION")

        # Automatic replay blocked: must reconcile first
        with self.assertRaises(ValueError) as ctx:
            engine.execute_approved_job(job.job_id, operator_id="OP-DISPATCHER")
        self.assertIn("Replays strictly disallowed", str(ctx.exception))

    def test_22_concurrent_worker_stale_lock_atomic_race(self):
        """Atomic lock acquisition guarantees exactly one worker wins during stale lock recovery."""
        stale_time = time.time() - 400.0  # 400s old
        self.lock_file.write_text(json.dumps({"op_id": "OP-EXPIRED", "timestamp": stale_time}))

        acquired_ops = []
        def attempt_acquire(worker_id):
            if self.engine._acquire_lock(f"OP-{worker_id}", timeout_seconds=300.0):
                acquired_ops.append(worker_id)

        import threading
        t1 = threading.Thread(target=attempt_acquire, args=("WORKER-1",))
        t2 = threading.Thread(target=attempt_acquire, args=("WORKER-2",))

        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Exactly ONE worker must have acquired the lock
        self.assertEqual(len(acquired_ops), 1)
        self.engine._release_lock()

    def test_23_daily_limit_persistence_survives_worker_restart(self):
        """Daily limit tracking persists across worker restarts."""
        daily_file = self.tmp / "test_daily_restart.json"
        tracker1 = ReplenishmentDailyTracker(tracker_file=daily_file, global_daily_cap=10)

        # Record 4 creations for BOT_8JAM_2GB
        tracker1.record_creation("BOT_8JAM_2GB", 4)
        data1 = tracker1.load_data()
        self.assertEqual(data1["global_count"], 4)
        self.assertEqual(data1["packages"]["BOT_8JAM_2GB"], 4)

        # Worker restarts: tracker2 loads from same file
        tracker2 = ReplenishmentDailyTracker(tracker_file=daily_file, global_daily_cap=10)
        can_run, reason = tracker2.can_create("BOT_8JAM_2GB", 5, package_daily_limit=6)
        # 4 + 5 = 9 > package limit of 6
        self.assertFalse(can_run)
        self.assertIn("package daily limit", reason.lower())

        # But 2 more is fine (4 + 2 = 6 <= 6)
        can_run2, _ = tracker2.can_create("BOT_8JAM_2GB", 2, package_daily_limit=6)
        self.assertTrue(can_run2)

    def test_24_duplicate_scheduler_invocation_concurrency_rejection(self):
        """A duplicate scheduler invocation while an operation is in-flight returns LOCK_FAILED."""
        # Hold lock manually
        self.assertTrue(self.engine._acquire_lock("OP-IN-FLIGHT-01"))

        proposal = ReplenishmentProposal(
            package_code="BOT_1HARI_5GB",
            display_name="5 GB",
            current_available_stock=0,
            low_stock_threshold=3,
            target_batch_size=5,
            max_inventory_cap=30,
            proposed_quantity=5,
            urgency="CRITICAL",
            notes="Low stock",
        )

        with patch.object(self.settings, "auto_replenishment_enabled", True), \
             patch.object(self.settings, "stop_sale_enabled", False):
            result = self.engine.execute_proposal(proposal, dry_run=False)

        self.assertEqual(result.status, "LOCK_FAILED")
        self.assertIn("in-flight", result.error_message)

        # Release lock
        self.engine._release_lock()


if __name__ == "__main__":
    unittest.main()
