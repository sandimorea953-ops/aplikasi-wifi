"""Unit tests for Ruijie Automated Voucher Replenishment Engine."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.services.ruijie_replenishment import (
    RuijieReplenishmentEngine,
    ReplenishmentCircuitBreaker,
    ReplenishmentProposal,
    OFFICIAL_REPLENISHMENT_POLICIES,
)
from app.domain.packages import BOT_PACKAGES


class RuijieReplenishmentTestSuite(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.tmp = Path(self.temp_dir.name)
        self.lock_file = self.tmp / "test_replenish.lock"

        self.mock_store = MagicMock()
        self.settings = Settings(
            environment="test",
            database_url=None,
            auto_replenishment_enabled=False,
            stop_sale_enabled=True,
        )
        self.cb = ReplenishmentCircuitBreaker(failure_threshold=3, cooldown_seconds=60.0)
        self.engine = RuijieReplenishmentEngine(
            store=self.mock_store,
            settings=self.settings,
            circuit_breaker=self.cb,
            lock_file=self.lock_file,
        )

    def test_01_proposal_generation_all_10_bot_packages(self):
        """Generates proposals for all 10 approved BOT packages."""
        # Mock empty inventory
        self.mock_store.get_inventory_summary.return_value = {}

        proposals = self.engine.generate_proposals()
        self.assertEqual(len(proposals), 10)

        codes = [p.package_code for p in proposals]
        for bot_pkg in BOT_PACKAGES:
            self.assertIn(bot_pkg.code, codes)

        # In empty inventory, all should be CRITICAL with proposed_quantity == target_batch_size
        for p in proposals:
            self.assertEqual(p.urgency, "CRITICAL")
            self.assertEqual(p.current_available_stock, 0)
            self.assertEqual(p.proposed_quantity, p.target_batch_size)

    def test_02_proposal_urgency_and_cap_bounding(self):
        """Tests that proposals respect low-stock threshold and never exceed max cap."""
        # Mock stock: BOT_8JAM_2GB has 2 available (threshold 3, cap 30) -> WARNING
        # BOT_1HARI_5GB has 49 available (cap 50, batch 10) -> propose max 1 (headroom)
        # BOT_3HARI_15GB has 30 available (cap 30) -> HEALTHY (propose 0)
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
        # Available 49, cap 50 -> headroom is 1, even though target batch is 10!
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

        # Create lock file simulating in-flight process
        self.lock_file.write_text("locked")

        # Temporarily enable in settings for test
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


if __name__ == "__main__":
    unittest.main()
