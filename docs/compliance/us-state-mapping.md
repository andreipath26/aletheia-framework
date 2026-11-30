# US State AI & Privacy Law Mapping

**Status:** Active  
**Milestone:** 2 (Runtime & Provider Flexibility)  
**Jurisdictions Covered:** Colorado, California, Texas, New York  

---

## 1. Overview

Aletheia's architectural positioning as a personal advisory system ("the user is sovereign, Aletheia advises; user decides") inherently minimizes regulatory exposure under emerging state-level algorithmic decision-making frameworks.

---

## 2. Statutory Analysis Matrix

| Jurisdiction | Statute | Key Obligations | Aletheia Architectural Guardrail |
|---|---|---|---|
| **Colorado** | Colorado AI Act (SB 24-205) | Developer & deployer duties to avoid algorithmic discrimination in consequential decisions. | Aletheia never executes consequential decisions. It acts purely as a private informational advisor with human authorization gates. |
| **California** | California ADMT (Automated Decision-Making Technology) & CCPA/CPRA | Opt-out rights, pre-use notices, and consumer profiling transparency. | Full local data custody. Data is never profiled or sold; audit trails provide transparency into all model interactions. |
| **Texas** | Texas TRAIGA (Responsible AI Governance Act) | Prohibitions against deceptive AI and unauthorized personal data exploitation. | Non-repudiation and cryptographic provenance via IPP ensure all AI outputs cite verifiable sources. |
| **New York** | NY RAISE Act / Emerging AI Legislation | Impact assessments and transparency requirements for high-risk deployments. | Local logging via cryptographic hash chains (EU AI Act & US alignment). |
