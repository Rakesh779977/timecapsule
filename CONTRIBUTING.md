# Contributing to TimeCapsule

Thank you for considering contributing to **TimeCapsule**!

## Development Setup

1. Clone the repository and copy `.env.example` to `.env`.
2. Install the Python SDK and backend dependencies in a virtual environment:
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   pip install -e sdk/python
   pip install -r backend/requirements-dev.txt
   ```
3. Install frontend dependencies:
   ```bash
   cd frontend && npm install
   ```

## Code Quality Checks

Run all checks locally before opening a pull request:

```bash
# Python lint & type-check
ruff check backend sdk worker demo scripts
mypy backend/app sdk/python/timecapsule

# Backend, SDK, Worker & Demo tests
pytest

# Frontend lint, type-check, unit tests & build
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

## Security & Privacy Guidelines

- Never commit `.env` files, API keys, passwords, or captured production data.
- Keep all redaction rules enabled by default in `timecapsule-sdk`.
- Preserve replay network isolation guarantees: the replay engine must never perform real outbound HTTP requests.
