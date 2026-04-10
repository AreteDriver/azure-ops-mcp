# Azure Ops MCP

Azure Operations MCP Server — a resident SRE with persistent memory, self-improving detection rules, and cost-aware operations.

An MCP server that gives any AI assistant (Claude Code, Cursor, Copilot) operational superpowers over Azure infrastructure. 13 tools (9 free + 4 Pro), Semantic Kernel integration, ChromaDB persistent memory, and self-improving detection rules that learn from outcomes.

## Features

- 13 operational tools (resource inventory, cost analysis, incident detection, remediation)
- Self-improving detection rules that learn from outcomes
- ChromaDB persistent incident memory
- Semantic Kernel plugin for hackathon compatibility
- AOMC license key gating (free + Pro tiers)
- Cost-tracked execution with budget awareness

## Installation

```bash
pip install -e .
```

## Usage

```bash
# Start MCP server (stdio transport)
azure-ops-mcp serve

# Check status
azure-ops-mcp status
```

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format .
```

## License

MIT
