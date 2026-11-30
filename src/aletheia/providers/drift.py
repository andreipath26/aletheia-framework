"""Provider Drift Checker for EU AI Act Article 25 Compliance.

Audits inference models and configurations to verify deployer status
and detect unintentional transition into statutory 'Provider' liabilities.
"""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

from aletheia.providers.base import BaseProvider


class DriftFinding(BaseModel):
    category: str
    severity: str
    message: str


class DriftReport(BaseModel):
    provider_id: str
    model: str
    status: str = Field(description="'COMPLIANT_DEPLOYER' or 'DRIFT_DETECTED'")
    reclassified_as_provider: bool = False
    findings: list[DriftFinding] = Field(default_factory=list)


class ProviderDriftChecker:
    """Verifies that provider usage complies with EU AI Act Deployer boundaries."""

    @staticmethod
    def audit(
        provider: BaseProvider,
        model: str,
        is_fine_tuned: bool = False,
        rebranded_name: str | None = None,
        intended_purpose: str = "personal_informational_advisory",
    ) -> DriftReport:
        findings: list[DriftFinding] = []
        reclassified = False

        # 1. Check for substantial modification / fine-tuning (Article 25(1)(b))
        if is_fine_tuned:
            findings.append(
                DriftFinding(
                    category="weight_modification",
                    severity="HIGH",
                    message=(
                        f"Model '{model}' has fine-tuned weights. Fine-tuning downstream "
                        "may reclassify Aletheia as an EU AI Act Provider under Article 25(1)(b)."
                    ),
                )
            )
            reclassified = True

        # 2. Check for rebranding / trademark replacement (Article 25(1)(a))
        if rebranded_name and rebranded_name.strip() and rebranded_name != model:
            findings.append(
                DriftFinding(
                    category="rebranding",
                    severity="HIGH",
                    message=(
                        f"Model '{model}' is presented under custom trademark '{rebranded_name}'. "
                        "Marketing an existing model under your own trademark triggers Provider status under Article 25(1)(a)."
                    ),
                )
            )
            reclassified = True

        # 3. Check intended purpose alignment
        allowed_purposes = {"personal_informational_advisory", "retrieval_augmented_generation"}
        if intended_purpose not in allowed_purposes:
            findings.append(
                DriftFinding(
                    category="purpose_modification",
                    severity="HIGH",
                    message=(
                        f"Intended purpose '{intended_purpose}' deviates from informational advisory. "
                        "Changing intended purpose can trigger High-Risk classification under Annex III."
                    ),
                )
            )
            reclassified = True

        status = "DRIFT_DETECTED" if reclassified else "COMPLIANT_DEPLOYER"
        return DriftReport(
            provider_id=provider.provider_id,
            model=model,
            status=status,
            reclassified_as_provider=reclassified,
            findings=findings,
        )
