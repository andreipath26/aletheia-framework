# Milestone 3 Technical Design: Domain Expert Integration (WHAXON)

**Status:** Approved for Implementation  
**Milestone:** 3 (Domain Expert Integration)  
**Governing Standard:** Agent Client Protocol (ACP) & Model Context Protocol (MCP)  

---

## 1. Overview & Objectives

Milestone 3 integrates **WHAXON** as Aletheia's first external domain expert module:
1. **Clear AGPL Separation:** WHAXON (licensed under AGPL-3.0) is consumed strictly as an independent external service communicating over standard JSON-RPC (MCP/ACP over stdio or HTTP). No WHAXON code is compiled, linked, or embedded inside Aletheia.
2. **Deterministic Governance:** Every action delegated to WHAXON requires a cryptographically validated Intent Provenance Protocol (IPP) token. Unauthorized scope expansions or target mismatches are blocked at the ACP adapter boundary before reaching the service.
3. **Audit Trail Completeness:** All WHAXON expert evaluations, target scopes, session IDs, and output findings are sealed in Aletheia's tamper-evident cryptographic hash chain.

---

## 2. Architecture & Communication Protocol

```
+-------------------------------------------------------------+
|                     Aletheia Framework                      |
|                                                             |
|   +-------------------+         +-----------------------+   |
|   |   Aletheia Core   | <-----> |   WhaxonACPAdapter    |   |
|   |  (IPP Governance) |         | (Token & Scope Gate)  |   |
|   +-------------------+         +-----------+-----------+   |
+---------------------------------------------|---------------+
                                              |
                     JSON-RPC (stdio / HTTP)  | (External Service Boundary)
                                              v
+-------------------------------------------------------------+
|                     WHAXON External Service                 |
|                                                             |
|   +-----------------------------------------------------+   |
|   |                WHAXON MCP / ACP Server              |   |
|   | - Deterministic Security & Code Auditing Engine     |   |
|   | - Target Validation & Execution Guardrails          |   |
|   +-----------------------------------------------------+   |
+-------------------------------------------------------------+
```

### 2.1 The External Service Boundary (AGPL Isolation)

To preserve Aletheia's permissive MIT license while interacting with WHAXON:
- Communication occurs strictly across a network or process boundary (JSON-RPC 2.0).
- The adapter does not import or link any WHAXON code.
- Data structures are serialized into standard JSON payloads.

### 2.2 WHAXON Tool Catalog

WHAXON exposes the following deterministic capabilities via MCP:
- `whaxon_scan_target`: Automated surface & vulnerability scan on an authorized domain/URI. (Required IPP Scope: `domain:whaxon:scan`)
- `whaxon_audit_code`: Deterministic static analysis on a designated source code directory. (Required IPP Scope: `domain:whaxon:audit`)
- `whaxon_check_guardrails`: Verification of hard policy guardrails against proposed agent actions. (Required IPP Scope: `domain:whaxon:guardrails`)

### 2.3 Scope & Target Enforcement

When an action is dispatched to WHAXON:
1. The `WhaxonACPAdapter` verifies that the incoming `IntentToken` contains the necessary scope (`domain:whaxon:scan`, etc.).
2. Target boundary verification: `token.constraints.allowed_targets` is checked against the target URI (e.g. `https://staging.internal.net/*`). If the target is not authorized, execution is rejected with a `ScopeViolationError`.
3. An audit record is created in `AuditLogChain`.

---

## 3. Definition of Done

- WHAXON tool catalog exposed via ACP/MCP.
- Token and scope enforcement prevents unauthorized scans.
- Target constraint filtering strictly prevents scanning non-consenting targets (per `PLAN.md` §6 Never-Built List).
- Full end-to-end execution path verified under automated unit and integration tests.
