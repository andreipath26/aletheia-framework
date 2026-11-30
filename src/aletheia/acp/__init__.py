"""Agent Client Protocol (ACP) for modular capabilities in Aletheia Framework."""

from aletheia.acp.module import ACPModule, MockACPModule
from aletheia.acp.protocol import (
    ACP_PROTOCOL_VERSION,
    ACPError,
    ACPRequest,
    ACPResponse,
    ToolDefinition,
)
from aletheia.acp.whaxon import (
    WhaxonACPAdapter,
    WhaxonMCPServer,
    WhaxonScopeViolationError,
    WhaxonSession,
)

__all__ = [
    "ACPError",
    "ACPModule",
    "ACPRequest",
    "ACPResponse",
    "ACP_PROTOCOL_VERSION",
    "MockACPModule",
    "ToolDefinition",
    "WhaxonACPAdapter",
    "WhaxonMCPServer",
    "WhaxonScopeViolationError",
    "WhaxonSession",
]
