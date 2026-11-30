# Provider Drift Assessment Protocol (EU AI Act Article 25)

**Status:** Active  
**Milestone:** 2 (Runtime & Provider Flexibility)  

---

## 1. The Provider Drift Problem

Under Article 25 of the EU AI Act, any distributor, deployer, or third party that modifies an existing AI model or GPAI system in a substantial manner is automatically reclassified as a **Provider** of the high-risk or GPAI system, assuming all associated statutory liabilities and conformity assessments.

Reclassification as a Provider occurs if the deployer:
1. Puts its own name or trademark on an AI system already placed on the market.
2. Makes a substantial modification to an AI system such that compliance is affected.
3. Modifies the intended purpose of an AI system not previously classified as high-risk.

---

## 2. Aletheia's Safe-Deployer Governance Boundary

Aletheia maintains strict adherence to the **Deployer Boundary**:

1. **No Fine-Tuning in Core Runtime:** Upstream foundational models are consumed unmodified via inference endpoints or quantized standard weights.
2. **Explicit Brand Attribution:** Aletheia transparently cites the model name (e.g. `claude-3-5-sonnet`, `gpt-4o`, `mistral-large`, `kiln-local`) in every completion metadata and audit log entry.
3. **Intent Boundaries:** The Intent Provenance Protocol (IPP) constrains models to informational advisory roles, preventing drift into uncertified autonomous or high-risk decision domains.
4. **Drift Auditing:** The `ProviderDriftChecker` tool continuously validates that active model configurations remain within their original developer-intended operational domain.
