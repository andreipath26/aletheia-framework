# GDPR Data Transfer & Privacy by Design Assessment

**Status:** Active  
**Milestone:** 2 (Runtime & Provider Flexibility)  
**Governing Regulation:** General Data Protection Regulation (GDPR) (Regulation (EU) 2016/679)  

---

## 1. Executive Summary

Aletheia is architected from inception to implement **Data Protection by Design and by Default** (GDPR Article 25). 
By running inference and document indexing locally on the user's hardware:
- All personal data remains exclusively within the user's perimeter.
- No third-party data processing agreements (DPAs) or cross-border data transfer mechanisms (GDPR Chapter V) are engaged by default.

---

## 2. Chapter V International Transfer Analysis

Under GDPR Chapter V (Articles 44–50), transfers of personal data to third countries or international organizations require adequacy decisions, appropriate safeguards (such as Standard Contractual Clauses - SCCs), or specific derogations (Article 49).

### 2.1 Local Execution (KILN, Ollama, llama.cpp)
- **Status:** **Zero Transfer.** Data is loaded into RAM and local GPU/CPU on the user's personal hardware.
- **Chapter V Application:** Completely avoided.

### 2.2 Cloud Providers (OpenAI, Anthropic, Google Gemini, DeepSeek, Mistral)
- **Status:** **Explicit User Consent & Derogation.**
- When a user chooses to query a cloud provider:
  1. The Intent Provenance Protocol (IPP) requires an explicit signed intent token granting authorization for the target provider and sensitivity level (`S1` or `S2`).
  2. Data classified as `S3` (sovereign personal data) is strictly blocked by the provider registry from egressing to any external network.
  3. All transfers are recorded with cryptographic timestamps in the tamper-evident audit log chain.
