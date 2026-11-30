"""End-to-end integration test for Aletheia Framework MVP.

Demonstrates:
1. Indexing a local directory of documents.
2. Issuing a cryptographically signed IPP Intent Token by a human principal.
3. Querying the AletheiaAdvisor core.
4. Receiving an answer with verifiable document citations.
5. Ensuring the query and action are sealed in the tamper-evident cryptographic audit log.
6. Verifying the complete audit log chain.
"""

from pathlib import Path
from aletheia.advisor import AletheiaAdvisor
from aletheia.ingestion import LocalIndexer
from aletheia.ipp import KeyPair, RevocationRegistry, create_root_token
from aletheia.log import AuditLogChain
from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse


class MockAdvisorProvider(BaseProvider):
    """Deterministic local provider for integration testing."""

    def __init__(self) -> None:
        super().__init__(provider_id="mock-kiln", base_url="http://local.test")

    def is_available(self) -> bool:
        return True

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        user_msg = messages[-1].content
        # Extract citations from user prompt context
        return CompletionResponse(
            model=model,
            content="Based on your notes in compliance.md, local execution is the GDPR default.",
        )


def test_end_to_end_mvp_workflow(tmp_path: Path):
    # 1. Setup local notes directory
    docs_dir = tmp_path / "my_documents"
    docs_dir.mkdir()
    compliance_note = docs_dir / "compliance.md"
    compliance_note.write_text(
        "# Privacy & Compliance Policy\n\n"
        "1. Local execution is the default mode to guarantee GDPR compliance.\n"
        "2. All actions require signed Intent Provenance Protocol tokens.\n"
        "3. Cryptographic audit trails are immutable.\n",
        encoding="utf-8",
    )

    # 2. Index documents
    indexer = LocalIndexer(root_dir=docs_dir)
    chunks_indexed = indexer.index()
    assert chunks_indexed > 0

    # 3. Setup IPP Keypairs & Issue Root Token
    principal = KeyPair.generate()
    advisor_agent = KeyPair.generate()

    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=advisor_agent.public_key_id,
        scopes=["documents:read", "query:advise"],
        ttl_seconds=3600,
    )
    assert token.verify_signature() is True

    # 4. Initialize Audit Log Chain and Advisor
    log_file = tmp_path / "audit.jsonl"
    audit_chain = AuditLogChain(log_file_path=log_file)
    registry = RevocationRegistry()
    provider = MockAdvisorProvider()

    advisor = AletheiaAdvisor(
        agent_keypair=advisor_agent,
        provider=provider,
        audit_chain=audit_chain,
        revocation_registry=registry,
    )

    # 5. Query the advisor
    result = advisor.advise(
        query="What is the GDPR compliance default?",
        token=token,
        indexer=indexer,
    )

    # 6. Verify result
    assert "compliance.md" in result.citations[0].relative_path
    assert "local execution is the default mode" in result.citations[0].excerpt.lower()
    assert result.token_id == token.token_id
    assert result.principal_id == principal.public_key_id
    assert result.audit_sequence == 1
    assert len(result.audit_hash) == 64

    # 7. Verify audit log integrity
    is_valid, err = audit_chain.verify_integrity()
    assert is_valid is True
    assert err is None
