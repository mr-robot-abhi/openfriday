# Friday

**A local-first personal AI assistant you can actually own.**  
Inspired by Jarvis/Friday — built to run on your machine, automate your work, and be reachable from your phone or iPad.

![Local-first](https://img.shields.io/badge/local--first-7cf7d4?style=flat-square) ![Python](https://img.shields.io/badge/python-3.10%2B-35b6ff?style=flat-square) ![License](https://img.shields.io/badge/license-MIT-ffd166?style=flat-square) ![Status](https://img.shields.io/badge/status-alpha-f7a8ff?style=flat-square)

> Friday is an open-source assistant with a real UI, a tool-using agent, task management, automations, voice input/replies, and phone-friendly access — designed to work with **free** LLM tiers (Ollama local, Hugging Face, Gemini).

---

## What it does

- **Chat that can act** — Friday uses tools to create/complete tasks, write notes, read/write workspace files, fetch URLs, and create automations.
- **Runs locally** — your data lives in a local SQLite DB + a local `workspace/` folder.
- **Automations** — schedule recurring or one-off routines (e.g. morning briefing every day, reminder at a time). Results are logged and can be pushed to your phone.
- **Phone / iPad access** — responsive web UI; open it from any device on your network. Add to Home Screen for an app-like feel.
- **Voice** — browser speech-to-text input + spoken replies (free, built into modern browsers).
- **Notifications** — optional push notifications via [ntfy](https://ntfy.sh) (free).
- **Pluggable brain** — use Ollama (free/local), Hugging Face Inference (free tier), Google Gemini (free tier), or any OpenAI-compatible API. A demo mode works with no keys.

## Quick start (5 minutes)

### 1) Prerequisites
- Python **3.10+** (`python --version`)
- (Recommended) [Ollama](https://ollama.com) for a free local LLM

### 2) Install & run

```bash
# in this folder
pip install -r requirements.txt

# configure
copy .env.example .env   # mac/linux: cp .env.example .env

# run
python main.py
```

Open **http://127.0.0.1:7749**.

### 3) Give Friday a brain (free)

**Option A — Ollama (best free/local option)**
```bash
# install Ollama from https://ollama.com, then:
ollama pull llama3.2
```
In `.env`:
```env
FRIDAY_LLM_PROVIDER=ollama
OLLAMA_MODEL=llama3.2
```

**Option B — Google Gemini (free tier)**
- Get a key: https://aistudio.google.com/app/apikey
```env
FRIDAY_LLM_PROVIDER=gemini
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-2.0-flash
```

**Option C — Hugging Face Inference (free tier)**
- Get a token: https://huggingface.co/settings/tokens
```env
FRIDAY_LLM_PROVIDER=huggingface
HUGGINGFACE_API_KEY=hf_your_token_here
HUGGINGFACE_MODEL=meta-llama/Llama-3.2-3B-Instruct
```

Restart `python main.py` after changes.

> No keys? Set `FRIDAY_LLM_PROVIDER=demo` to run the UI and basic commands offline.

## Use it from your phone / iPad

1. Run Friday on your PC.
2. Find your PC's LAN IP (Windows: `ipconfig` → IPv4 Address, e.g. `192.168.1.50`).
3. On your phone/iPad (same Wi‑Fi), open: `http://192.168.1.50:7749`.
4. Add to Home Screen for an app-like experience.
5. **Set an API key** before exposing beyond your PC:

```env
FRIDAY_API_KEY=choose-a-long-random-secret
```
Then enter the same key in the app's **Settings → API key** on your phone.

For access away from home, use a secure tunnel (Tailscale recommended). See [GUIDE.md](GUIDE.md).

## Automations & phone updates

Create automations in the **Automations** tab (or ask Friday in chat: "remind me every morning at 9 to review my tasks").

To receive results on your phone/iPad for free:
1. Install the **ntfy** app (iOS/Android) or use the web app.
2. Pick a private topic name (e.g. `friday-yourname-9283`).
3. In `.env`:
```env
NTFY_TOPIC=friday-yourname-9283
NTFY_SERVER=https://ntfy.sh
```
4. Subscribe to the same topic in the ntfy app. Friday will push automation results there.

## Project structure

```
.
├── main.py                 # entry point
├── .env.example            # configuration template
├── requirements.txt
├── GUIDE.md                # ultra-detailed setup/build guide
├── friday/
│   ├── server.py           # HTTP server + API
│   ├── agent.py            # tool-using agent loop
│   ├── llm.py              # LLM providers (Ollama/HF/Gemini/OpenAI/demo)
│   ├── tools.py            # built-in tools (tasks, files, web, notify, etc.)
│   ├── db.py               # SQLite persistence
│   ├── scheduler_runner.py # automation runner
│   ├── scheduler.py        # schedule helpers
│   ├── config.py           # env config
│   └── static/             # web UI (HTML/CSS/JS)
├── data/                   # local DB (created at runtime, gitignored)
└── workspace/              # assistant's sandboxed working folder
```

## Built-in tools

| Tool | What it does |
|---|---|
| `get_time` | Current local time |
| `list/create/complete_task` | Manage your to-do list |
| `list/read/write_file` | Work with files inside `workspace/` (sandboxed) |
| `append_note` | Quick notes to `workspace/notes.md` |
| `fetch_url` | Fetch and read a web page (basic) |
| `create/list_automations` | Schedule recurring/one-off routines |
| `notify` | Push a notification via ntfy |
| `run_shell` | Run a shell command (**disabled by default**, enable with `FRIDAY_ALLOW_SHELL=true`) |

## Security notes

- Friday is designed for **personal/local use**. By default it binds to `0.0.0.0` so your phone can reach it — **set `FRIDAY_API_KEY`** if you're on a shared network.
- The shell tool is **off by default**. Only enable it if you understand the risk.
- File tools are sandboxed to the `workspace/` directory.
- Your API keys stay in `.env` on your machine. Never commit `.env`.

## Extending Friday

- Add a new tool: see `friday/tools.py` (subclass `Tool`, add to `ALL_TOOLS`).
- Add a new LLM provider: see `friday/llm.py`.
- Add UI: `friday/static/`.
- Build with an AI coding agent: see the **"Build/extend with Google Antigravity"** section in [GUIDE.md](GUIDE.md) — includes copy-paste prompts.

## Roadmap

- [ ] Cron expressions for automations
- [ ] Calendar integration (Google Calendar)
- [ ] Email/Telegram/WhatsApp connectors
- [ ] Plugin/skill system (drop-in tools)
- [ ] RAG over local documents
- [ ] Multi-user auth
- [ ] Desktop tray app / installer
- [ ] PWA manifest + offline shell

## Contributing

PRs welcome! See [CONTRIBUTING.md](CONTRIBUTING.md). Good first issues: new tools, UI polish, docs, tests.

## License

MIT — see [LICENSE](LICENSE).

---

Built to be owned, not rented. If you make Friday better, open a PR so everyone benefits.
