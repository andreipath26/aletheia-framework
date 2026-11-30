# Milestone 2 Technical Design: Runtime & Provider Flexibility

**Status:** Approved for Implementation  
**Milestone:** 2 (Runtime & Provider Flexibility)  
**Governing Standard:** Unified Provider Abstraction & Governance-Native Routing  

---

## 1. Overview & Objectives

Milestone 2 delivers runtime freedom and provider-agnostic flexibility to Aletheia:
1. **Unified Interface:** The core codebase interacts with a uniform abstraction layer across both local engines (KILN, Ollama, llama.cpp) and cloud frontier models (OpenAI, Anthropic, Google Gemini, DeepSeek, Mistral).
2. **Mid-Session Switching & Fallback:** Users and agents can dynamically switch providers or leverage seamless fallback chains (e.g., local KILN -> Ollama -> cloud with consent).
3. **Governance-Enforced Routing:** IPP tokens determine provider eligibility. For instance, an IPP token with `max_sensitivity: "S3"` or `spend_limit_cents: 0` will structurally prohibit routing requests to external cloud providers.
4. **Regulatory & Compliance Assurance:** Model classification memos, EU AI Act provider-drift verification, and GDPR Chapter V international transfer minimization.

---

## 2. Architecture & Components

```
                   +---------------------------+
                   |     Aletheia Core         |
                   +-------------+-------------+
                                 |
                                 v
                   +---------------------------+
                   |     ProviderRegistry      |
                   |  (IPP Governance Gate)    |
                   +-------------+-------------+
                                 |
                +----------------+----------------+
                |                                 |
                v                                 v
     +--------------------+            +--------------------+
     |   Local Providers  |            |  Cloud Providers   |
     |  - KILN            |            |  - OpenAI          |
     |  - Ollama          |            |  - Anthropic       |
     |  - llama.cpp       |            |  - Gemini          |
     |                    |            |  - DeepSeek        |
     |                    |            |  - Mistral         |
     +--------------------+            +--------------------+
```

### 2.1 Provider Metadata & Base Contract

Each provider adapter implements `BaseProvider`:
- `provider_id`: String identifier (e.g., `"kiln"`, `"ollama"`, `"openai"`, `"anthropic"`, `"gemini"`).
- `is_local`: Boolean indicating whether execution remains on the user's hardware.
- `is_available()`: Health-check / ping ensuring the provider is reachable.
- `generate(messages, model, temperature, max_tokens)`: Standardized completion call returning `CompletionResponse`.

### 2.2 Provider Adapters

- **Local:**
  - `KILNClient`: Fast local inference via native socket/HTTP Ollama API.
  - `OllamaProvider`: Native `/api/chat` integration.
  - `LlamaCppProvider`: `/v1/chat/completions` integration with llama.cpp server.
- **Cloud:**
  - `OpenAICompatibleProvider`: Reusable for OpenAI, DeepSeek, and Mistral via `/v1/chat/completions`.
  - `AnthropicProvider`: Anthropic Claude Messages API (`/v1/messages`).
  - `GeminiProvider`: Google Gemini REST API (`v1beta/models/...:generateContent`).

### 2.3 Fallback Provider Chain

`FallbackProvider` wraps an ordered list of providers:
- Attempts the primary provider first (e.g. KILN).
- If unavailable or returning a connection error, immediately falls back to the next eligible provider (e.g. Ollama).
- Emits audit log events on fallback.

### 2.4 Governance-Enforced Provider Registry

`ProviderRegistry` manages available providers and enforces IPP governance invariants:
- **Sensitivity Enforcement:** If the query's IPP token has `max_sensitivity == "S3"` (sovereign data), cloud providers are strictly prohibited.
- **Spend Limits:** If the query's IPP token has `spend_limit_cents == 0`, commercial cloud APIs requiring spend are blocked unless marked zero-cost.

---

## 3. Compliance Documentation Deliverables

- `docs/compliance/model-classification-memos.md`: Model classification under EU AI Act for all 8 providers.
- `docs/compliance/gdpr-transfers.md`: Compliance analysis under GDPR Article 25 (Privacy by Design) and Chapter V.
- `docs/compliance/us-state-mapping.md`: Obligations mapping under Texas TRAIGA, Colorado AI Act, California ADMT, and NY RAISE Act.
- `docs/compliance/provider-drift.md`: Systematic criteria to audit provider drift vs deployer status.
