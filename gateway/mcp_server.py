from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from app.agentops.tools import check_service_health, restart_service, search_policy


mcp = FastMCP("enterprise-it-support")


@mcp.tool()
def policy_search(query: str, limit: int = 3) -> list[dict]:
    """Search versioned enterprise IT policies. Returns policy IDs and governed rules."""
    return search_policy(query, limit)


@mcp.tool()
def service_health(service_name: str) -> dict:
    """Read service health evidence without changing enterprise systems."""
    return check_service_health(service_name)


@mcp.tool()
def approved_service_restart(
    service_name: str,
    approval_identity: str,
    dry_run: bool = True,
) -> dict:
    """Restart a service only with a named approval identity; dry-run defaults to true."""
    return restart_service(service_name, approval_identity, dry_run)


if __name__ == "__main__":
    mcp.run()
