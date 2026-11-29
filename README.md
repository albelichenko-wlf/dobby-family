# Dobby Family OS

Private family assistant built on Hermes Agent.

## Current functionality
- Telegram conversational assistant
- OpenAI Codex LLM
- Shared Google Calendar integration
- Calendar read/create/update/delete

## Infrastructure
- Production: Google Cloud Compute Engine
- Source control: GitHub
- Development: Mac
- Backups: GCP Machine Images and snapshots

## Roadmap
- Voice and document intake
- Gmail and Google Drive
- Family Administration and Invoice Manager
- Shopping, travel and pet care

## Security
Secrets, tokens, private messages and runtime data
must never be committed to Git.

## Development

Open the repository in GitHub Codespaces to install the locked development
dependencies automatically. For local work, use Python 3.14.2 and uv 0.13.10.

```sh
uv sync --locked
uv run --no-sync python -m compileall -q calendar tests
uv run --no-sync ruff check tests
uv run --no-sync pytest -q
```

Tests use synthetic data and mocked Google Calendar calls. See the
[development rules](AGENTS.md), [architecture](docs/architecture.md), and
[manual release and recovery runbook](docs/operations.md).
