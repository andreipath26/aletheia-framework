# Aletheia Framework — Resume From Cold

**Read this first. It takes under five minutes.**

**Status:** Alpha
**Stage:** Milestone 3 (Domain Expert Integration) complete.
**Last commit:** (in progress)
**Current phase:** Milestone 4 — Provider Routing & Release
**Next unit of work:** Sensitivity classification (S1/S2/S3), multi-user RBAC, Trust Center, and public release preparation

---

## What This Project Is

Aletheia is the integration layer for a three-project stack: KILN (runtime), WHAXON (domain expert), and Aletheia (memory and advisor). The core is domain-agnostic. Domain expertise plugs in via the Agent Client Protocol (ACP). Governance is enforced structurally via the Intent Provenance Protocol (IPP).

The user is the sovereign. Aletheia advises; the user decides. No professional action executes without explicit human authorization, enforced cryptographically, not by policy.

## Where the Project Lives

- Local: `/home/andreipath/Desktop/ALETHEIA FRAMEWORK/`
- Remote: `https://github.com/andreipath26/aletheia-framework`

## Current work

The local CLI runs cited KILN queries and read-only external WHAXON diagnostics. The verification workflow runs the Python suite and a live smoke test using public fixture notes. See the README for operator commands. The WHAXON scan and code audit examples still return fixture findings.

## Next milestone

M4 includes sensitivity-based routing, redaction, role-based access, documentation, and release validation. Verify live provider behavior separately for each provider before release.

