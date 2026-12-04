from __future__ import annotations

from dataclasses import dataclass, field

from tendergraph.agents.evidence import EvidenceCollector


@dataclass
class AgentDeps:
    """Per-message dependencies: the shared services, the conversation context and a fresh evidence collector."""

    services: object  # tendergraph.api.state.Services
    session_id: str
    tender_ocid: str | None = None
    organization_id: str | None = None
    evidence: EvidenceCollector = field(default_factory=EvidenceCollector)
    proposals: list[dict] = field(default_factory=list)
    tool_log: list[dict] = field(default_factory=list)
