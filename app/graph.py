"""Public entry point used by the CLI and the web assistant."""
from app.agents.orchestrator import build_graph

__all__ = ["build_graph"]
