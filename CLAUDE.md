# Azure Ops MCP

Azure Operations MCP Server — a resident SRE with persistent memory, self-improving detection rules, and cost-aware operations.

## Architecture

```
src/azure_ops_mcp/
├── server.py          # MCP server entry point (stdio transport)
├── cli.py             # Typer CLI (serve, status)
├── config.py          # Pydantic config (Azure, cost, memory)
├── agent/
│   └── kernel.py      # Semantic Kernel plugin wrapping all tools
├── tools/
│   ├── base.py        # AzureTool ABC + ToolResult + cost-tracked execution
│   ├── health.py      # azure_health_check — resource health scan
│   ├── logs.py        # azure_query_logs — KQL + natural language shortcuts
│   ├── cost_snapshot.py # azure_cost_snapshot — spend + anomaly detection
│   ├── diagnose.py    # azure_diagnose — deep resource investigation
│   ├── diff.py        # azure_diff — what changed recently
│   ├── security.py    # azure_security_posture — Defender findings
│   ├── runbook.py     # azure_runbook_execute — with safety gates
│   ├── correlate.py   # azure_correlate — incident memory search
│   └── ops_cost.py    # ops_cost_report — agent's own cost receipt
├── memory/
│   └── store.py       # ChromaDB-backed incident memory
├── cost/
│   └── tracker.py     # Per-session + per-incident cost tracking
└── rules/
    └── engine.py      # Self-improving detection rules
```

## Commands

```bash
# Dev install
pip install -e ".[dev]"

# Tests
pytest

# Lint
ruff check . && ruff format .

# Run MCP server
azure-ops-mcp serve

# Check status
azure-ops-mcp status
```

## Key Patterns

- Every tool call is cost-tracked via `CostTracker`
- Budget gates prevent runaway spending (session + per-incident)
- Incident memory persists in ChromaDB at `~/.azure-ops-mcp/chromadb/`
- Detection rules self-tune confidence based on outcomes
- Rules auto-disable after 10+ fires with <20% precision
- Runbook execution has dry-run default + destructive action gates
- Semantic Kernel plugin exposes all tools as `@kernel_function`
- MCP server uses stdio transport for universal compatibility

## Target Hackathon

Microsoft AI Agents Hackathon — "Best Python Agent" track
