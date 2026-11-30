# Model Classification Memos (EU AI Act & Regulatory Inventory)

**Status:** Active  
**Milestone:** 2 (Runtime & Provider Flexibility)  
**Governing Regulation:** EU AI Act (Regulation (EU) 2024/1689), Articles 50, 51, 52  

---

## 1. Regulatory Context

Under the EU AI Act, General-Purpose AI (GPAI) models are subject to transparency and copyright documentation obligations (Article 53). Downstream integrators using third-party models qualify as **Deployers** (Article 3(4)) unless substantial modifications or rebranding are performed, which would trigger **Provider** status (Article 25).

Aletheia integrates models strictly as a **Deployer**: models are called unmodified via standard APIs without altering model weights or purpose.

---

## 2. Provider Inventory & Classifications

| Provider | Model Tier | Runtime Type | Deployer / Provider Status | Transparency Category |
|---|---|---|---|---|
| **KILN** | Local Quantized (GGUF) | Local Hardware | Deployer (Local Runtime) | Minimal Risk / Open Architecture |
| **Ollama** | Local Open Weight (Llama, Mistral) | Local Hardware | Deployer (Local Host) | Minimal Risk / Open Weights |
| **llama.cpp** | Local Quantized Executables | Local Hardware | Deployer (Local Runtime) | Minimal Risk / Open Source |
| **OpenAI** | GPT-4o / GPT-4o-mini | Cloud API (US/EU) | Deployer (Unmodified Cloud API) | GPAI with Systemic Risk / Commercial |
| **Anthropic** | Claude 3.5 Sonnet / Haiku | Cloud API (US) | Deployer (Unmodified Cloud API) | GPAI / Commercial |
| **Google** | Gemini 1.5 Pro / Flash | Cloud API (Global) | Deployer (Unmodified Cloud API) | GPAI with Systemic Risk / Commercial |
| **DeepSeek** | DeepSeek V3 / R1 | Cloud API | Deployer (Unmodified Cloud API) | GPAI / Open Weights & Commercial API |
| **Mistral** | Mistral Large / Small / NeMo | Cloud API (EU) | Deployer (Unmodified Cloud API) | GPAI / European Sovereign Provider |

---

## 3. Individual Classification Memos

### Memo 2.1: Local Engines (KILN, Ollama, llama.cpp)
- **Deployment Topology:** 100% on-premises / edge device running on the user's sovereign hardware.
- **Data Exfiltration Risk:** None (air-gapped and offline capable).
- **Compliance Obligations:** No cross-border data transfer assessments required under GDPR Chapter V. Unmodified deployment ensures freedom from downstream provider liabilities under AI Act Article 25.

### Memo 2.2: European Cloud Provider (Mistral AI)
- **Deployment Topology:** Cloud API hosted in European data centers.
- **Data Exfiltration Risk:** Low; intra-EEA transfers without requiring Standard Contractual Clauses (SCCs).
- **Compliance Profile:** Preferred cloud fallback for EEA-domiciled users adhering to EU digital sovereignty policies.

### Memo 2.3: US Cloud Frontier Providers (OpenAI, Anthropic, Google Gemini)
- **Deployment Topology:** HTTPS REST endpoints in US/global availability regions.
- **Data Exfiltration Risk:** Subject to GDPR Chapter V cross-border transfer scrutiny.
- **Guardrails:** Invocation prohibited when IPP tokens indicate sensitivity `S3` or zero spend. Explicit human authorization required per query.
