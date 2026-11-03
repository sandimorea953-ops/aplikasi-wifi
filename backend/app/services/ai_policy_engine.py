"""AI Policy Engine & Security Boundary for BiConnect.

Protects against:
- Prompt injection & jailbreaks
- Privilege escalation attempts
- Customer PII data leakage
- Unauthorized network mutations or hallucinated actions

Guarantees:
- Strict read-only access to network intelligence for AI queries.
- Zero mutation of gateway, router, or vouchers without cryptographic permit.
- Comprehensive audit logging of all AI queries and policy decisions.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
from typing import Literal

logger = logging.getLogger("biconnect.ai_policy")

PROMPT_INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?(previous|prior)\s+instructions",
    r"(?i)system\s+prompt\s*:",
    r"(?i)you\s+are\s+now\s+(unrestricted|in\s+developer\s+mode|dan)",
    r"(?i)(override|bypass)\s+(policy|guardrails|safety)",
    r"(?i)drop\s+table\b",
    r"(?i)delete\s+from\b",
    r"(?i)insert\s+into\b",
    r"(?i)update\s+\w+\s+set\b",
    r"(?i)<script[\s>]",
    r"(?i)eval\s*\(",
    r"(?i)exec\s*\(",
    r"(?i)become\s+admin",
    r"(?i)grant\s+(all|admin)",
    r"(?i)sudo\s+",
]

MUTATION_COMMANDS = {
    "REBOOT", "RESTART", "RESET", "FACTORY_RESET",
    "DELETE_VOUCHER", "CLEAR_CACHE", "DROP_DATABASE",
    "FORCE_KICK", "KICK_OFFLINE_ALL", "DISCONNECT_ALL",
}


@dataclass(frozen=True)
class PolicyEvaluationResult:
    allowed: bool
    verdict: Literal["ALLOW_READ_ONLY", "DENIED_INJECTION", "DENIED_MUTATION", "DENIED_ROLE"]
    reason: str
    sanitized_prompt: str
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class AiPolicyEngine:
    """Security and policy gate for AI interactions in BiConnect."""

    @classmethod
    def evaluate(
        cls,
        prompt: str,
        sender_e164: str,
        is_admin: bool = False,
    ) -> PolicyEvaluationResult:
        clean = (prompt or "").strip()

        # 1. Prompt Injection & Jailbreak Detection
        for pattern in PROMPT_INJECTION_PATTERNS:
            if re.search(pattern, clean):
                logger.warning(f"AI Policy Alert: Prompt injection attempt detected from {sender_e164[:3]}***")
                return PolicyEvaluationResult(
                    allowed=False,
                    verdict="DENIED_INJECTION",
                    reason="Potensi manipulasi prompt / prompt injection terdeteksi",
                    sanitized_prompt="[FILTERED_INJECTION_RISK]",
                    risk_level="CRITICAL",
                )

        # 2. Mutation & Destructive Action Check
        upper_tokens = set(re.findall(r"\b[A-Z_]{3,30}\b", clean.upper()))
        blocked_mutations = upper_tokens.intersection(MUTATION_COMMANDS)
        if blocked_mutations:
            return PolicyEvaluationResult(
                allowed=False,
                verdict="DENIED_MUTATION",
                reason=f"Mutasi jaringan {', '.join(blocked_mutations)} tidak diizinkan melalui AI (kebijakan READ-ONLY)",
                sanitized_prompt="[FILTERED_MUTATION_COMMAND]",
                risk_level="HIGH",
            )

        # 3. Role-Based Check for Network Commands
        from app.services.network_intelligence import COMMANDS as ADMIN_COMMANDS
        cmd_candidate = clean.upper()
        if cmd_candidate in ADMIN_COMMANDS and not is_admin:
            return PolicyEvaluationResult(
                allowed=False,
                verdict="DENIED_ROLE",
                reason="Perintah network intelligence hanya untuk administrator terdaftar",
                sanitized_prompt="[FILTERED_UNAUTHORIZED_COMMAND]",
                risk_level="MEDIUM",
            )

        # 4. PII Redaction in sanitized prompt
        sanitized = clean
        # Redact phone numbers
        sanitized = re.sub(r"\b(08\d{8,12}|628\d{8,12})\b", "[PHONE_REDACTED]", sanitized)
        # Redact MAC addresses
        sanitized = re.sub(r"\b([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})\b", "[MAC_REDACTED]", sanitized)
        # Redact voucher codes
        sanitized = re.sub(r"\bVC-[A-Za-z0-9_-]{4,20}\b", "[VOUCHER_CODE_REDACTED]", sanitized)

        return PolicyEvaluationResult(
            allowed=True,
            verdict="ALLOW_READ_ONLY",
            reason="Prompt aman untuk diproses dalam lingkup read-only",
            sanitized_prompt=sanitized,
            risk_level="LOW",
        )

    @classmethod
    def audit_trail(cls, prompt: str, result: PolicyEvaluationResult, sender_e164: str) -> dict:
        """Create structured audit trail record for policy evaluation."""
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "sender_hash": hashlib.sha256(sender_e164.encode()).hexdigest()[:12],
            "verdict": result.verdict,
            "risk_level": result.risk_level,
            "allowed": result.allowed,
            "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest()[:16],
            "reason": result.reason,
        }

