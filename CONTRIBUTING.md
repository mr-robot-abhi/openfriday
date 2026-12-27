# Contributing to Friday

Thanks for your interest in contributing to Friday! Contributions of all kinds are welcome — bug fixes, new tools, LLM provider adapters, UI improvements, tests, and documentation.

## Getting started

1. Fork the repository and clone your fork locally.
2. Create a virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   # Windows (PowerShell)
   .\.venv\Scripts\Activate.ps1
   # macOS / Linux
   source .venv/bin/activate

   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and configure an LLM provider (or set `FRIDAY_LLM_PROVIDER=demo` for offline testing).
4. Start the app:
   ```bash
   python main.py
   ```

## Development guidelines

- **Keep it simple and dependency-light.** The backend uses the Python standard library HTTP server + SQLite (plus `python-dotenv`); the frontend uses vanilla HTML/CSS/JS with no build step.
- **Stay safe by default.**
  - Keep `run_shell` disabled unless explicitly opted in via `FRIDAY_ALLOW_SHELL=true`.
  - Keep file operations sandboxed to `workspace/`.
  - Never commit `.env`, API keys, tokens, or local database files (`data/`).
- **Follow existing patterns.**
  - New tools: subclass `Tool` in `friday/tools.py`, register in `ALL_TOOLS`, and update the tool table in `README.md`.
  - New LLM providers: add an adapter in `friday/llm.py`, wire it into `config.py` / `.env.example`, and document it in `GUIDE.md`.
  - UI changes: keep the responsive layout usable on desktop, phone, and iPad.

## Testing your changes

Before opening a pull request:

```bash
python -m compileall main.py friday
```

Also manually verify the affected flow in the UI (`http://127.0.0.1:7749`) — including `demo` mode if your change touches chat or agent logic.

## Submitting a pull request

1. Create a descriptive branch from `main` (e.g., `feat/calendar-tool` or `fix/scheduler-timezone`).
2. Keep each PR focused on a single change.
3. Update `README.md` or `GUIDE.md` if behavior or configuration changes.
4. Open a pull request with a clear summary and how you tested it.

## Reporting issues

Open a GitHub issue with:
- What you expected vs. what happened
- Steps to reproduce
- Your OS, Python version, and `FRIDAY_LLM_PROVIDER` (never paste API keys!)

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
