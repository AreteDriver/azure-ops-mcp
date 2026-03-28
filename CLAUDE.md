# Azure Ops MCP

Azure Operations MCP Server — a resident SRE with persistent memory, self-improving detection rules, and cost-aware operations.

## Project Overview

- **Name**: azure-ops-mcp
- **Version**: 0.1.0
- **Language**: Python 3.10+
- **Package Manager**: pip (setuptools)
- **License**: MIT
- **Tests**: 96 passing (pytest)
- **Target**: Microsoft AI Agents Hackathon — "Best Python Agent" track

An MCP server that gives any AI assistant (Claude Code, Cursor, Copilot) operational superpowers over Azure infrastructure. 13 tools total: 9 free + 4 Pro. Uses Semantic Kernel for hackathon judging, ChromaDB for persistent incident memory, and self-improving detection rules that learn from outcomes.

## Architecture

```
src/azure_ops_mcp/
├── server.py          # MCP server entry point (stdio transport)
├── cli.py             # Typer CLI (serve, status)
├── config.py          # Pydantic config (Azure, cost, memory)
├── licensing.py       # AOMC- license key validation (local → cache → server → fail-open)
├── gates.py           # @require_pro / @require_pro_async decorators
├── machine_id.py      # SHA-256(hostname:username) for license validation
├── agent/
│   └── kernel.py      # Semantic Kernel plugin wrapping all tools as @kernel_function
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
│   ├── ops_cost.py    # ops_cost_report — agent's own cost receipt
│   ├── handoff.py     # shift_handoff + get_last_handoff (Pro)
│   └── runbook_gen.py # generate_runbook + search_runbooks (Pro)
├── memory/
│   └── store.py       # ChromaDB-backed incident memory
├── cost/
│   └── tracker.py     # Per-session + per-incident cost tracking with budget gates
└── rules/
    └── engine.py      # Self-improving detection rules with persistence
```

## Common Commands

```bash
# Dev install
pip install -e ".[dev]"

# Run all tests
pytest -v

# Run tests with coverage
pytest --cov=azure_ops_mcp --cov-report=term-missing

# Lint (always run BOTH)
ruff check . && ruff format .

# Run MCP server (stdio transport)
azure-ops-mcp serve

# Check status (config + tier + memory stats)
azure-ops-mcp status

# Set budget for session
azure-ops-mcp serve --budget 10.0
```

## Coding Standards

- **Style**: ruff (line-length 100, target py310)
- **Rules**: E, F, I, N, W, UP
- **Types**: Pydantic models for config, dataclasses for data records
- **Async**: All tools are async (pytest-asyncio with auto mode)
- **Imports**: absolute, sorted by ruff
- **Paths**: pathlib everywhere, never os.path
- **Tests**: pytest with tmp_path for isolation, mock license checks in tests that hit gates

## Anti-Patterns

- **Never store plaintext license keys** — SHA-256 hash only on server, cache file is 0o600
- **Never skip cost tracking** — every tool call goes through `AzureTool.run()` which records cost
- **Never bypass budget gates** — `can_spend()` check happens before every tool execution
- **Never hard-code Azure credentials** — use `DefaultAzureCredential` (env vars / managed identity)
- **Never call Azure SDK in tests** — mock at the tool level, test business logic only
- **Avoid `time.time()` for IDs** — use `itertools.count()` to prevent collisions (see runbook_gen.py)

## Dependencies

### Runtime
- `azure-identity`, `azure-mgmt-*`, `azure-monitor-query` — Azure SDK
- `semantic-kernel` — Agent framework (hackathon requirement)
- `mcp` — Model Context Protocol server
- `chromadb` — Persistent incident memory
- `pydantic` — Configuration and models
- `httpx` — License server validation
- `typer`, `rich` — CLI

### Dev
- `pytest`, `pytest-asyncio`, `pytest-cov` — Testing
- `ruff` — Linting and formatting
- `respx` — HTTP mocking

## Key Patterns

- Every tool call is cost-tracked via `CostTracker`
- Budget gates prevent runaway spending (session + per-incident limits)
- Incident memory persists in ChromaDB at `~/.azure-ops-mcp/chromadb/`
- Detection rules self-tune confidence based on outcomes (Pro only)
- Rules auto-disable after 10+ fires with <20% precision
- Runbook execution has dry-run default + destructive action gates
- Semantic Kernel plugin exposes all 13 tools as `@kernel_function`
- MCP server uses stdio transport for universal compatibility
- License validation: local checksum → 24h cache → server → fail-open

## Git Conventions

- **Style**: Conventional commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`)
- **Branch**: Work on `main` (pre-release, single developer)
- **Tests**: Must pass before committing (`pytest -v`)
- **Lint**: Must be clean before committing (`ruff check . && ruff format .`)

## Domain Context

### Free vs Pro Tier
- **Free**: 9 Azure tools, MCP server, basic memory (50 incidents), 5 static rules
- **Pro** ($8/mo): Unlimited memory, self-improving rules, shift handoff, runbook generation, ROI dashboard
- **Key format**: `AOMC-XXXX-XXXX-XXXX`, salt `azure-ops-mcp-v1`
- **License server**: `cmdf-license.fly.dev` (shared with anchormd, agent-lint, ai-spend, promptctl, context-hygiene)

### Target Hackathon
Microsoft AI Agents Hackathon — "Best Python Agent" track. Required: eligible agentic framework (Semantic Kernel). 5-minute max demo video. Submission via GitHub Issues on `microsoft/AI_Agents_Hackathon`.
