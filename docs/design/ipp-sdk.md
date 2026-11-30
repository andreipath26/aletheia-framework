# IPP SDK Technical Design Document

**Status:** Approved for Implementation  
**Milestone:** 1 (Governance Foundation)  
**Standard Reference:** IETF `draft-haberkamp-ipp-01`  

---

## 1. Overview & Objective

The **Intent Provenance Protocol (IPP)** is the constitutional governance foundation of the Aletheia Framework. It guarantees that:
1. Every automated action is cryptographically tied to an explicit, authenticated human intent.
2. Authority delegation strictly adheres to the **Narrowing Invariant**: child/delegated tokens cannot exceed or expand upon parent tokens in scope, capability, or duration.
3. Every operation produces verifiable lineage and can be revoked locally in offline/air-gapped environments without dependency on central cloud services.

---

## 2. Token Architecture & Data Model

### 2.1 IntentToken Schema

Each token is an immutable cryptographically signed entity:

```json
{
  "token_id": "urn:uuid:6ba7b810-9dad-11d1-80b4-00c04fd430c8",
  "principal_id": "ed25519:pubkey_of_human_principal",
  "delegate_id": "ed25519:pubkey_of_agent",
  "parent_token_id": null,
  "issued_at": 1732953600,
  "expires_at": 1732957200,
  "delegation_depth": 2,
  "scopes": ["documents:read", "query:advise"],
  "constraints": {
    "max_sensitivity": "S2",
    "allowed_targets": ["local://docs/*"],
    "spend_limit_cents": 0
  },
  "signature": "base64_encoded_ed25519_signature",
  "lineage": []
}
```

### 2.2 The Narrowing Invariant

When an agent issues a `DerivedToken` from a `ParentToken`:
1. **Scope Narrowing:** `child.scopes ⊆ parent.scopes`. No new permissions can be introduced.
2. **Expiry Narrowing:** `child.expires_at <= parent.expires_at`. A child token cannot outlive its parent.
3. **Delegation Depth:** `child.delegation_depth < parent.delegation_depth`. Must strictly decrement (`parent.delegation_depth - 1`). If `parent.delegation_depth <= 0`, delegation is rejected.
4. **Constraints Narrowing:** Any boundary in parent constraints (e.g., target patterns, max sensitivity) must be equal or more restrictive in child constraints.
5. **Lineage Integrity:** The child token includes the parent token ID and parent signature in its lineage array, forming an unbroken cryptographic chain back to the root `principal_id`.

---

## 3. Cryptographic Implementation

- **Algorithm:** Ed25519 (`cryptography.hazmat.primitives.asymmetric.ed25519`)
- **Canonical Serialization:** Deterministic JSON (RFC 8785 / JCS) to ensure canonical byte representations before signing and hashing.
- **Verification:**
  - Token signature is verified against the signer's Ed25519 public key.
  - Lineage chain signatures are recursively verified up to the root principal.
  - Active validity window checked against system clock (`issued_at <= now <= expires_at`).

---

## 4. Local Revocation Registry

To support air-gapped, privacy-preserving, and offline environments:
- Revocation registry maintains revoked `token_id`s, timestamp, and optional revocation reason.
- Stored locally with optional SQLite persistence and memory caching.
- Revoking a parent token recursively invalidates all derived descendant tokens in the lineage chain.

---

## 5. Test & Validation Plan

1. **Unit Tests:**
   - Ed25519 key generation, sign, verify.
   - Canonical serialization consistency.
   - Root token creation and validation.
   - Successful delegation within bounds.
   - Delegation rejections on Narrowing Invariant violations:
     - Scope escalation (`child.scopes` has permissions not in `parent.scopes`).
     - Lifetime extension (`child.expires_at > parent.expires_at`).
     - Depth exhaustion (`delegation_depth == 0`).
     - Constraint relaxation (e.g. relaxing sensitivity from S1 to S3).
   - Tampered payload signature failure.
   - Revocation checks (single and cascading lineage revocation).
