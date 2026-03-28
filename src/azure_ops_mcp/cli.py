"""CLI entry point for azure-ops-mcp."""

from __future__ import annotations

import asyncio

import typer

app = typer.Typer(help="Azure Operations MCP Server — a resident SRE with persistent memory")


@app.command()
def serve(
    budget: float = typer.Option(5.0, help="Session budget in USD"),
    data_dir: str = typer.Option("", help="Data directory for persistent storage"),
) -> None:
    """Start the MCP server over stdio."""
    from azure_ops_mcp.config import ServerConfig

    config = ServerConfig()
    config.cost.budget_per_session = budget
    if data_dir:
        from pathlib import Path

        config.memory.data_dir = Path(data_dir)

    from azure_ops_mcp.server import run_server

    asyncio.run(run_server(config))


@app.command()
def status() -> None:
    """Show current configuration and memory stats."""
    from rich.console import Console
    from rich.table import Table

    from azure_ops_mcp.config import ServerConfig
    from azure_ops_mcp.memory import IncidentMemory

    console = Console()
    config = ServerConfig()

    console.print("[bold]Azure Ops MCP Server[/bold]")
    console.print(f"  Subscription: {config.azure.subscription_id or '(not set)'}")
    console.print(f"  Resource Group: {config.azure.resource_group or '(not set)'}")
    console.print(f"  Workspace ID: {config.azure.workspace_id or '(not set)'}")
    console.print(f"  Data Dir: {config.memory.data_dir}")
    console.print(f"  Session Budget: ${config.cost.budget_per_session}")

    # License tier
    from azure_ops_mcp.licensing import get_license_info

    info = get_license_info()
    tier_color = "green" if info.tier.value == "pro" else "yellow"
    console.print(f"  Tier: [{tier_color}]{info.tier.value.upper()}[/{tier_color}]")
    if info.degraded:
        console.print("  [dim](degraded — license server unreachable)[/dim]")
    if info.email:
        console.print(f"  Email: {info.email}")

    try:
        memory = IncidentMemory(data_dir=config.memory.data_dir)
        stats = memory.get_stats()
        limit = "unlimited" if info.tier.value == "pro" else "50"

        table = Table(title="Incident Memory")
        table.add_column("Metric")
        table.add_column("Value")
        table.add_row("Total Incidents", str(stats["total_incidents"]))
        table.add_row("Incident Limit", limit)
        table.add_row("Noise Incidents", str(stats["noise_incidents"]))
        table.add_row("Noise Rate", f"{stats['noise_rate']:.1%}")
        console.print(table)
    except Exception as e:
        console.print(f"  Memory: [red]Error: {e}[/red]")


if __name__ == "__main__":
    app()
