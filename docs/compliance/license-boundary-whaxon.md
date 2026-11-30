# WHAXON AGPL-3.0 License Boundary & Architectural Isolation Memo

**Status:** Approved  
**Milestone:** 3 (Domain Expert Integration)  
**Governing Licenses:** MIT (Aletheia Framework Core) & GNU AGPL-3.0-or-later (WHAXON)  

---

## 1. Legal Analysis & Separation Doctrine

Aletheia is licensed under the permissive MIT License, whereas WHAXON is licensed under the GNU Affero General Public License (AGPL-3.0-or-later). Under the Free Software Foundation's (FSF) established licensing guidelines and legal precedents:

1. **Independent Work vs. Combined Work:**
   A work is not deemed a derivative or combined work subject to AGPL copyleft obligations if it communicates with an AGPL program exclusively across an independent process boundary via standard protocols (such as standard JSON-RPC over pipes or sockets), exchanging independent data structures without sharing memory space or internal data representations.

2. **Aletheia Architectural Implementation:**
   - Aletheia Core communicates with WHAXON exclusively via standard Agent Client Protocol (ACP) and Model Context Protocol (MCP) JSON-RPC 2.0 messages.
   - Aletheia contains zero lines of WHAXON source code.
   - No static or dynamic binary linking occurs.
   - WHAXON operates as an independent service / separate operating system process.

---

## 2. Guidelines for Contributors and Deployers

1. **No Direct Linking:** Never import, bundle, or link WHAXON Python packages or C-extensions directly into `aletheia-framework`.
2. **Standard Protocol Usage:** All interactions must proceed through `WhaxonACPAdapter` over documented JSON-RPC endpoints.
3. **Distribution Independence:** Aletheia and WHAXON are packaged, versioned, and distributed as independent software entities.
