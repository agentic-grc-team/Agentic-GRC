# Agentic-GRC

AI-powered GRC assessment platform developed as part of the international student project.

| Folder | Contents |
|---|---|
| [`backend/`](backend/README.md) | FastAPI API, database models and migrations, services and tests |
| [`backend/app/agent/`](backend/app/agent/README.md) | Interview agent: LangGraph state machine over a local Ollama model, or Gemini for synthetic data only (ADR 0005) |
| [`frontend/`](frontend/README.md) | Web application |
| [`docs/architecture.md`](docs/architecture.md) | Architecture and technical overview: components, login, organization isolation and roles, deployment |
| [`docs/handover.md`](docs/handover.md) | Technical handover: infrastructure, dependencies, configuration, updates, backups, maintenance, access and known limits |
| [`docs/decisions/`](docs/decisions/) | Architecture decision records |
| [`docs/design/`](docs/design/) | Design documents, such as the reasoning trace schema |
| [`docs/knowledge-base/`](docs/knowledge-base/) | The csf-0.3 knowledge base: scope, questions, mappings, coverage and traceability |
| [`docs/testing/`](docs/testing/) | Acceptance tests traced to user stories, evaluations and the NIST baseline comparison |
| [`docs/coding-standards.md`](docs/coding-standards.md) | Code style and local quality checks |

For local Ollama setup, configuration, benchmarks, and the alpha demo checklist, see [docs/ollama-setup.md](docs/ollama-setup.md).
