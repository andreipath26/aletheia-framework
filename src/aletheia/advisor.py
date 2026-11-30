"""Aletheia Personal Advisor Core Engine.

Coordinates Intent Provenance Protocol (IPP) tokens, local indexing,
inference runtime, and the tamper-evident audit log chain.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field

from aletheia.ingestion import Citation, LocalIndexer
from aletheia.ipp import (
    Constraints,
    IntentToken,
    KeyPair,
    RevocationRegistry,
    create_root_token,
)
from aletheia.log import AuditLogChain
from aletheia.providers import BaseProvider, CompletionMessage


class AdviseResult(BaseModel):
    """The result of an advisory query."""

    answer: str
    token_id: str
    principal_id: str
    citations: list[Citation]
    audit_sequence: int
    audit_hash: str


class AletheiaAdvisor:
    """The governed local advisor core."""

    def __init__(
        self,
        agent_keypair: KeyPair,
        provider: BaseProvider,
        audit_chain: AuditLogChain,
        revocation_registry: RevocationRegistry | None = None,
    ) -> None:
        self.agent_keypair = agent_keypair
        self.provider = provider
        self.audit_chain = audit_chain
        self.registry = revocation_registry or RevocationRegistry()

    def advise(
        self,
        query: str,
        token: IntentToken,
        indexer: LocalIndexer,
        model: str = "kiln-local-default",
    ) -> AdviseResult:
        """Executes a governed advisory query:
        1. Validates the incoming IPP token (checks temporal validity, scopes, revocation).
        2. Retrieves cited passages from the local indexer.
        3. Formulates the prompt with provenance constraints.
        4. Queries the inference provider.
        5. Records the entire interaction in the tamper-evident audit log chain.
        """
        # 1. Validate IPP token
        is_valid, reason = self.registry.validate_token(
            token=token,
            required_scope="query:advise",
        )
        if not is_valid:
            self.audit_chain.append(
                event_type="policy.denied",
                principal_id=token.principal_id,
                token_id=token.token_id,
                details={"query": query, "reason": reason},
            )
            raise PermissionError(f"IPP Governance rejected query: {reason}")

        # 2. Retrieve citations
        citations = indexer.retrieve(query)

        # 3. Format prompt
        context_blocks = []
        for i, c in enumerate(citations, 1):
            context_blocks.append(
                f"[{i}] File: {c.relative_path} (Lines {c.line_start}-{c.line_end}):\n{c.excerpt}"
            )
        context_str = "\n\n".join(context_blocks) if context_blocks else "No local documents matched."

        messages = [
            CompletionMessage(
                role="system",
                content=(
                    "You are Aletheia, a privacy-first personal AI advisor. "
                    "You advise the user based solely on their cited notes and knowledge. "
                    "Always reference the sources provided. Never execute professional actions without consent."
                ),
            ),
            CompletionMessage(
                role="user",
                content=f"Context:\n{context_str}\n\nUser Question: {query}",
            ),
        ]

        # 4. Generate answer
        resp = self.provider.generate(messages=messages, model=model)
        answer_text = resp.content

        # 5. Record to tamper-evident audit log
        log_entry = self.audit_chain.append(
            event_type="query.advised",
            principal_id=token.principal_id,
            token_id=token.token_id,
            details={
                "query": query,
                "model": resp.model,
                "citations_count": len(citations),
                "citations": [c.model_dump() for c in citations],
            },
        )

        return AdviseResult(
            answer=answer_text,
            token_id=token.token_id,
            principal_id=token.principal_id,
            citations=citations,
            audit_sequence=log_entry.sequence,
            audit_hash=log_entry.entry_hash,
        )
