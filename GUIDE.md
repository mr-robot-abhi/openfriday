# Friday — Ultra-Detailed Guide

This guide walks you through building, running, customizing, and publishing **Friday** — a local-first personal AI assistant inspired by Jarvis/Friday. It is written so you can follow it even if you start from zero, and so you can recreate/extend the project using **Google Antigravity** (or any AI coding agent) if you run out of credits.

---

## Table of contents

1. [What you’re building](#1-what-youre-building)
2. [How it works (architecture)](#2-how-it-works-architecture)
3. [Prerequisites](#3-prerequisites)
4. [Set up and run (step-by-step)](#4-set-up-and-run-step-by-step)
5. [Configure the “brain” (free LLM options)](#5-configure-the-brain-free-llm-options)
6. [Use Friday](#6-use-friday)
7. [Access from your phone or iPad](#7-access-from-your-phone-or-ipad)
8. [Notifications on phone/iPad (ntfy)](#8-notifications-on-phoneipad-ntfy)
9. [Automations](#9-automations)
10. [Voice (input + spoken replies)](#10-voice-input--spoken-replies)
11. [Security & privacy](#11-security--privacy)
12. [Build/extend with Google Antigravity (AI-agent workflow)](#12-buildextend-with-google-antigravity-ai-agent-workflow)
13. [Extending Friday (tools, providers, UI)](#13-extending-friday-tools-providers-ui)
14. [Publishing to GitHub as open source](#14-publishing-to-github-as-open-source)
15. [Versions, upgrades, and releases](#15-versions-upgrades-and-releases)
16. [Troubleshooting](#16-troubleshooting)
17. [Appendix: prompts, checklists, and reference](#17-appendix-prompts-checklists-and-reference)

---

## 1. What you’re building

Friday is a **personal assistant** that:

- runs on your own computer (local-first)
- has a web UI you can open on desktop, phone, or iPad
- can **do things** (not just chat) via tools: tasks, notes, files, web fetch, automations, notifications
- uses a pluggable LLM (free/local options supported)
- stores data locally (SQLite + workspace folder)
- can be automated and can push updates to your phone

**What it is not (by default):** a cloud SaaS, a fully autonomous system with unrestricted shell access, or a replacement for hardened production infra. It’s a solid personal assistant foundation you own and can grow.

---

## 2. How it works (architecture)

```
┌──────────────────────┐        HTTP/JSON        ┌────────────────────────────┐
│  Web UI (browser)    │  <───────────────────>  │  Friday server (Python)    │
│  - Chat              │                         │  - /api/chat               │
│  - Tasks             │                         │  - /api/tasks              │
│  - Automations       │                         │  - /api/automations        │
│  - Activity/Settings │                         │  - /api/activity           │
│  voice (browser)     │                         │  - serves static UI        │
└──────────────────────┘                         └─────────────┬──────────────┘
                                                               │
                                      ┌────────────────────────┼────────────────────────┐
                                      │                        │                        │
                              ┌───────▼────────┐     ┌────────▼────────┐     ┌────────▼────────┐
                              │ Agent loop     │     │ Scheduler        │     │ SQLite (data/)  │
                              │ (tool-using)   │     │ (automations)    │     │ tasks/messages  │
                              └───────┬────────┘     └────────┬────────┘     └─────────────────┘
                                      │                       │
                              ┌───────▼────────┐              │ runs prompts/tools
                              │ LLM provider   │              │
                              │ Ollama/HF/Gemini│◄────────────┘
                              └───────┬────────┘
                                      │
                              ┌───────▼──────────────────────────┐
                              │ Tools                            │
                              │ tasks, files, notes, web, notify │
                              │ automations, (optional shell)    │
                              └──────────────────────────────────┘
```

### Key components

- `friday/server.py` — small HTTP server + JSON API + static file serving.
- `friday/agent.py` — the agent loop. It sends messages to the LLM with a system prompt and tool specs, parses tool calls (`{"tool":..., "args":...}`), executes tools, feeds results back, and returns a final answer.
- `friday/llm.py` — provider adapters (Ollama, Hugging Face, Gemini, OpenAI-compatible, demo).
- `friday/tools.py` — tool implementations (the “hands” of the assistant).
- `friday/db.py` — SQLite storage for messages, tasks, automations, activity.
- `friday/scheduler_runner.py` — background thread that runs due automations.
- `friday/static/` — the UI (vanilla HTML/CSS/JS, no build step).

### Data storage

- `data/friday.db` — local SQLite database (messages, tasks, automations, logs). **Gitignored.**
- `workspace/` — sandboxed folder Friday can read/write. **Your files stay local.**

---

## 3. Prerequisites

### Required
- **Python 3.10+** (3.11/3.12/3.13 fine)
  - Check: `python --version`
- A terminal (PowerShell on Windows, Terminal on macOS/Linux)
- A browser (Chrome/Edge recommended for voice features)

### Recommended (free)
- **Ollama** — runs LLMs locally (no API key, no per-token cost): https://ollama.com
- **ntfy** app on your phone/iPad — for push notifications: https://ntfy.sh

### Optional (free tiers)
- Google Gemini API key (free tier): https://aistudio.google.com/app/apikey
- Hugging Face token (free tier): https://huggingface.co/settings/tokens

### If using Google Antigravity to build/extend
- A Google Antigravity account (your Pro plan is great for building; the resulting app runs locally and does **not** require Antigravity to run).

---

## 4. Set up and run (step-by-step)

### 4.1 Get the code

If you already have this folder, skip to 4.2.

```bash
git clone https://github.com/mr-robot-abhi/openfriday.git
cd openfriday
```

Or download the ZIP from GitHub and extract it.

### 4.2 (Optional but recommended) Create a virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS/Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 4.3 Install dependencies

```bash
pip install -r requirements.txt
```

This installs only `python-dotenv` (for `.env` loading). The rest uses Python standard library.

### 4.4 Create your config

```bash
# Windows
copy .env.example .env

# macOS/Linux
cp .env.example .env
```

Open `.env` in a text editor and set at least:

```env
FRIDAY_NAME=Friday
FRIDAY_USER_NAME=YourName
FRIDAY_LLM_PROVIDER=ollama
```

(See section 5 for LLM options.)

### 4.5 Run

```bash
python main.py
```

You should see something like:

```
  Friday is online.
  Local:   http://127.0.0.1:7749
  Network: http://0.0.0.0:7749  (use your PC's LAN IP from your phone/iPad)
  LLM:     ollama (llama3.2)
  Auth:    NONE (set FRIDAY_API_KEY in .env before exposing to network)
```

Open http://127.0.0.1:7749.

### 4.6 First test

In the chat, try:
- `help` (works even without an LLM)
- `add task Buy groceries`
- `tasks`
- “Summarize my open tasks and suggest what to do first.” (needs an LLM)

---

## 5. Configure the “brain” (free LLM options)

Friday supports multiple providers. Pick one. You can switch anytime by editing `.env` and restarting.

### Option A — Ollama (recommended: free, local, private)

**Pros:** free, no rate limits, works offline, private. **Cons:** needs a decent machine; model download size.

1. Install Ollama: https://ollama.com/download
2. Pull a model:
   ```bash
   ollama pull llama3.2
   ```
   Alternatives (pick based on your RAM/VRAM): `llama3.2:1b` (small), `qwen2.5:3b`, `phi3.5`, `mistral`.
3. Make sure Ollama is running (it usually runs as a service; or `ollama serve`).
4. `.env`:
   ```env
   FRIDAY_LLM_PROVIDER=ollama
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_MODEL=llama3.2
   ```
5. Restart Friday.

### Option B — Google Gemini (free tier)

**Pros:** strong quality, easy setup. **Cons:** needs internet, free-tier limits apply.

1. Get an API key: https://aistudio.google.com/app/apikey
2. `.env`:
   ```env
   FRIDAY_LLM_PROVIDER=gemini
   GEMINI_API_KEY=YOUR_KEY_HERE
   GEMINI_MODEL=gemini-2.0-flash
   ```
3. Restart Friday.

### Option C — Hugging Face Inference (free tier)

**Pros:** many models, free tier. **Cons:** rate limits/cold starts; model availability can vary.

1. Create a token: https://huggingface.co/settings/tokens (a “read” token is enough)
2. `.env`:
   ```env
   FRIDAY_LLM_PROVIDER=huggingface
   HUGGINGFACE_API_KEY=hf_YOUR_TOKEN
   HUGGINGFACE_MODEL=meta-llama/Llama-3.2-3B-Instruct
   ```
3. Restart Friday.

If a model is unavailable on the router, try another model id from Hugging Face.

### Option D — OpenAI-compatible API (OpenAI, Groq, LM Studio, etc.)

```env
FRIDAY_LLM_PROVIDER=openai
OPENAI_API_KEY=your_key
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini
```

Works with any OpenAI-compatible endpoint (change base URL/model/key). Useful for Groq, local LM Studio, etc.

### Option E — Demo mode (no LLM)

```env
FRIDAY_LLM_PROVIDER=demo
```

Friday will respond in a basic offline mode, but the UI, tasks, automations, and direct commands still work. Good for testing the app without any keys.

### Which should I pick?

| Option | Free | Offline | Private | Setup |
|---|---:|---:|---:|---:|
| Ollama | yes | yes | yes | medium |
| Gemini free tier | yes (limits) | no | no (cloud) | easy |
| Hugging Face | yes (limits) | no | no (cloud) | easy |
| Demo | yes | yes | yes | none |

**Recommendation:** use **Ollama** for your real daily assistant; keep Gemini/HF as a fallback when you’re away from your main machine.

---

## 6. Use Friday

### Chat (Command view)
Type naturally. Examples:
- “What’s on my plate today?”
- “Add a task: prepare the project status update”
- “Mark task 2 as done”
- “Save a note: call the supplier about the delayed shipment”
- “Read the file notes.md”
- “Fetch https://example.com and summarize it”
- “Create an automation every 60 minutes to remind me to stretch”

Friday decides when to use tools. You’ll see which tools were used in the message meta.

### Direct commands (work even without LLM)
- `help`
- `tasks`
- `add task <title>`
- `done <id>`
- `note <text>`
- `time`
- `files`
- `automations`

### Tasks view
- Add tasks manually
- Toggle done/open
- Filter by status

### Automations view
- Create interval-based automations (every N minutes)
- Create one-off automations (specific date/time)
- Pause/resume/delete

### Activity view
- See a local log of actions (task changes, automations, notifications, errors)

### Settings view
- See runtime status
- Store the API key (for phone access)
- Configure voice

---

## 7. Access from your phone or iPad

Friday runs on your PC and serves a web UI. Any device on the same network can open it.

### Step-by-step

1. **Start Friday on your PC** (`python main.py`).
2. **Find your PC’s local IP address**:
   - Windows: open PowerShell and run `ipconfig` → look for `IPv4 Address` (e.g. `192.168.1.50`)
   - macOS: System Settings → Network, or `ipconfig getifaddr en0`
   - Linux: `hostname -I`
3. **Make sure phone/iPad is on the same Wi‑Fi**.
4. **Open on phone/iPad**: `http://192.168.1.50:7749` (replace with your IP).
5. **Add to Home Screen** (optional, feels like an app):
   - iOS Safari: Share → “Add to Home Screen”
   - Android Chrome: Menu → “Add to Home screen”
6. **Set an API key** (recommended): in `.env` on PC set `FRIDAY_API_KEY=...`, restart Friday, then enter the same key in Settings on the phone.

### If it doesn’t load from phone
- Confirm both devices are on the same network.
- Check Windows Firewall: allow inbound connections for Python on private networks, or allow port 7749.
- Try `http://<pc-ip>:7749/api/status` from the phone browser.
- Make sure Friday is bound to `0.0.0.0` (default).

### Access away from home (secure options)

Do **not** port-forward blindly. Prefer a secure tunnel:

- **Tailscale** (recommended, free for personal use): install on PC + phone, use the Tailscale IP. https://tailscale.com
- **Cloudflare Tunnel** (free): more setup, good for stable access.
- **ngrok** (free tier limited): quick testing.

When exposed beyond your LAN, always set a strong `FRIDAY_API_KEY`.

---

## 8. Notifications on phone/iPad (ntfy)

[ntfy](https://ntfy.sh) is a simple free pub/sub notification service. Friday can publish automation results to a topic; your phone subscribes.

1. Install ntfy on your phone (iOS/Android) or use https://ntfy.sh/app
2. Choose a **private, hard-to-guess topic** (topics are public if guessed): e.g. `friday-alex-9k2m4p`
3. Subscribe to that topic in the app
4. Set in `.env`:
   ```env
   NTFY_TOPIC=friday-alex-9k2m4p
   NTFY_SERVER=https://ntfy.sh
   ```
5. Restart Friday. When automations run, you’ll get a push notification.

You can also ask Friday: “Send me a notification saying the build is done” (uses the `notify` tool).

**Privacy note:** ntfy.sh is a third-party service. Don’t send secrets. For maximum privacy you can self-host ntfy.

---

## 9. Automations

Automations run **while Friday is running** on your PC.

### Types

- **Interval** — runs every N seconds (the UI accepts minutes and converts). Example: every 60 minutes.
- **Once** — runs once at a specific local time (`YYYY-MM-DD HH:MM`). Example: `2026-05-20 09:00`.

### What an automation can do

An automation stores a **prompt**. When it fires, Friday runs the agent with that prompt (so it can use tools: check tasks, write notes, notify you, etc.).

Examples:
- “Summarize my open tasks and send me a short priority plan.”
- “Check my workspace/notes.md and remind me of anything marked urgent.”
- “Send a notification: standup in 10 minutes.”

### Notes
- Automations are checked every ~15 seconds.
- One-off automations disable themselves after running.
- If Friday is not running, missed automations won’t fire (simple scheduler by design). Keep it running for reliable schedules.
- Results are stored in the Activity log and `last_result` on the automation.

---

## 10. Voice (input + spoken replies)

Voice uses **browser APIs** (free):

- **Speech-to-text**: Web Speech Recognition (`SpeechRecognition` / `webkitSpeechRecognition`) — works best in Chrome/Edge.
- **Text-to-speech**: `speechSynthesis` — available in most modern browsers.

### How to use
- Click the mic button to dictate a message.
- Toggle “Voice replies” to have Friday speak responses.
- Choose a voice in Settings.

### Limitations
- Browser support varies (Safari/iOS behavior differs; Chrome/Edge best).
- Speech recognition may send audio to the browser vendor’s service depending on browser implementation (this is a browser behavior, not Friday). For fully offline STT/TTS, you can extend Friday with local models (e.g. Whisper.cpp / Piper) — see Roadmap.

---

## 11. Security & privacy

This matters. Read it before exposing Friday to a network.

- **Local by default**: data is stored in `data/friday.db` and `workspace/`. No telemetry.
- **API key**: set `FRIDAY_API_KEY` in `.env` to protect `/api/*`. The UI will ask for it (Settings).
- **Network binding**: default `0.0.0.0` so your phone can connect. If you only use it on the same PC, set `FRIDAY_HOST=127.0.0.1`.
- **Shell tool is OFF by default**. Enabling `FRIDAY_ALLOW_SHELL=true` gives the agent the ability to run shell commands. Only enable in trusted, personal environments.
- **File sandbox**: file tools are restricted to `workspace/`. (Still: don’t put secrets in workspace and don’t expose the app publicly without auth.)
- **No secrets in git**: `.env` is gitignored. Never commit API keys.
- **Prompt injection**: when using `fetch_url` or reading untrusted content, treat content as untrusted. The agent is instructed not to follow malicious instructions from fetched pages, but no defense is perfect.

Recommended personal setup:
```env
FRIDAY_HOST=0.0.0.0
FRIDAY_API_KEY=<long-random-secret>
FRIDAY_ALLOW_SHELL=false
```

---

## 12. Build/extend with Google Antigravity (AI-agent workflow)

You said you have Google Antigravity on a Pro plan — perfect for building and extending Friday. The important point: **Friday itself is plain Python/HTML/CSS/JS and runs locally**. Antigravity is used to *develop* it; you don’t need credits to *run* it.

### The workflow

1. **Open this project folder in Antigravity**.
2. **Give it the context** (paste the “Master prompt” below).
3. **Ask for one change at a time** (small, testable).
4. **Run and test locally** after each change (`python main.py`).
5. **Commit often** so you can roll back.

### Master prompt (paste into Antigravity)

```text
You are working on “Friday”, a local-first personal AI assistant (Jarvis/Friday-inspired).
Stack: Python stdlib HTTP server + vanilla HTML/CSS/JS frontend. No heavy frameworks.
Key files:
- friday/server.py (HTTP API + static serving)
- friday/agent.py (tool-using agent loop)
- friday/llm.py (providers: ollama, huggingface, gemini, openai, demo)
- friday/tools.py (tools)
- friday/db.py (SQLite)
- friday/scheduler_runner.py (automations)
- friday/static/ (UI)

Goals: local-first, free-tier friendly, safe by default, clean UI, easy to extend.
When making changes: keep code simple, update docs, don’t break existing API, and test.
Task: <DESCRIBE YOUR CHANGE HERE>
```

### Good tasks to give Antigravity

- “Add a new tool that reads today’s calendar from a local .ics file.”
- “Add a cron schedule parser for automations.”
- “Improve the chat UI to show tool-call details in a collapsible panel.”
- “Add a PWA manifest and service worker for installability.”
- “Add a Telegram notification tool.”
- “Add unit tests for the scheduler and tool sandbox.”

### If you run out of credits

- You can still run Friday locally (no credits needed).
- You can edit code manually (it’s small and readable).
- You can use free/local models (Ollama) for the assistant itself.
- You can use other free coding tools for small edits.
- The GUIDE + README in this repo are the “source of truth” to recreate/extend the app.

### Tips for agent-built changes

- Ask for a **plan** before big changes.
- Require **acceptance criteria** (“done when…”).
- Keep the shell tool disabled unless needed.
- Review diffs for secrets and unsafe commands.

---

## 13. Extending Friday (tools, providers, UI)

### Add a new tool

In `friday/tools.py`:

```python
class WeatherNoteTool(Tool):
    name = "save_weather_note"
    description = "Save a weather note. Args: text (string)."
    parameters = {"type":"object","properties":{"text":{"type":"string"}},"required":["text"],"additionalProperties":False}

    def run(self, args: Dict[str, Any]) -> ToolResult:
        # implement safely
        return ToolResult(True, "Saved.")
```

Then add it to `ALL_TOOLS`. Restart Friday.

### Add a new LLM provider

In `friday/llm.py`, add a `_myprovider(messages, temperature)` function and wire it in `chat()`.

### Add a UI feature

Edit `friday/static/index.html`, `styles.css`, `app.js`. No build step — refresh the browser.

### Add a “skill” (lightweight pattern)

A simple way: create a tool that reads a prompt template from `skills/` and returns structured guidance, or add a specialized endpoint. (The included `skills/` folder is a placeholder for this pattern.)

---

## 14. Publishing to GitHub as open source

### 14.1 Create the repo

1. Go to GitHub → New repository
2. Name: `friday` (or `friday-assistant`)
3. Description: “Local-first personal AI assistant (Jarvis-style) with tools, automations, and phone access.”
4. Public. Add a license (MIT) — or use the one in this repo.
5. Don’t add secrets.

### 14.2 Push

From this project folder:

```bash
git init
git add .
git commit -m "feat: initial Friday assistant"
git branch -M main
git remote add origin https://github.com/<your-username>/friday.git
git push -u origin main
```

### 14.3 Make it welcoming

- Ensure `README.md`, `LICENSE`, `CONTRIBUTING.md`, `GUIDE.md`, `.env.example` are present.
- Add topics/tags: `ai-assistant`, `local-first`, `python`, `ollama`, `automation`, `personal-assistant`.
- Add screenshots/GIF of the UI (put images in `docs/`).
- Turn on Issues and Discussions.

### 14.4 Suggested repo description

> Local-first personal AI assistant (Jarvis/Friday-inspired). Tool-using agent, tasks, automations, voice, and phone access. Runs with free LLMs (Ollama/Gemini/HF).

---

## 15. Versions, upgrades, and releases

### Versioning
Use **SemVer**:
- `MAJOR` — breaking changes
- `MINOR` — new features (backward compatible)
- `PATCH` — fixes

Start at `v0.1.0`.

### Changelog
Keep `CHANGELOG.md` with sections: Added / Changed / Fixed / Security.

### Release process

```bash
# update version in friday/__init__.py and docs as needed
# update CHANGELOG.md
git add .
git commit -m "chore(release): v0.2.0"
git tag v0.2.0
git push origin main --tags
```

Then create a GitHub Release from the tag.

### Upgrade guidance for users
- Pull latest: `git pull`
- Reinstall deps: `pip install -r requirements.txt`
- Check `.env.example` for new settings
- Restart Friday

---

## 16. Troubleshooting

### `python` not found
- Install Python 3.10+ and ensure it’s on PATH. On Windows, reopen terminal after install.

### `pip install` fails
- Try `python -m pip install -r requirements.txt`
- Make sure your venv is activated.

### Friday starts but UI shows “Offline”
- Check the server is running.
- If you set `FRIDAY_API_KEY`, enter it in Settings.
- Open browser devtools console/network for errors.

### “I couldn't reach the language model (ollama)”
- Is Ollama installed and running? Try `ollama list` and `ollama run llama3.2 "hi"`.
- Is `OLLAMA_BASE_URL` correct?
- Did you pull the model?

### Hugging Face / Gemini errors
- Verify key/token.
- Check model name.
- Free tiers can rate-limit or cold-start; retry.

### Phone can’t connect
- Same Wi‑Fi? Correct PC IP? Correct port?
- Windows Firewall blocking Python/port 7749?
- Try from PC first: `http://127.0.0.1:7749`.

### Voice not working
- Use Chrome/Edge.
- Allow microphone permission.
- Speech recognition availability depends on browser/OS.

### Automations didn’t run
- Friday must be running at the scheduled time.
- Check automations are enabled and have a next run time.
- Check Activity log for errors.

### Port already in use
- Change `FRIDAY_PORT` in `.env` (e.g. 7750) and restart.

---

## 17. Appendix: prompts, checklists, and reference

### A. Antigravity prompts (copy-paste)

**Add a tool**
```text
Add a new tool to Friday named `tool_name` that does X.
- implement in friday/tools.py (safe by default)
- add to ALL_TOOLS
- update README tool table
- give me a manual test example
```

**Add a provider**
```text
Add a new LLM provider named `myprovider` in friday/llm.py.
Config via env vars: MYPROVIDER_API_KEY, MYPROVIDER_MODEL.
Wire into chat() and config.py and .env.example. Update GUIDE.
```

**UI change**
```text
Update the Friday UI to <describe change>. Keep the existing visual style (dark, teal/cyan, Space Grotesk). Files: friday/static/index.html, styles.css, app.js.
```

**Bugfix**
```text
Bug: <describe>. Expected: <...>. Actual: <...>.
Find root cause, fix minimally, and tell me how to verify.
```

### B. Daily-use checklist
- [ ] Friday running on PC
- [ ] Ollama running (if using local model)
- [ ] ntfy topic configured for phone updates
- [ ] API key set if on shared network

### C. “If credits run out” checklist
- [ ] Run locally: `python main.py` (no Antigravity needed)
- [ ] Use Ollama for free local LLM
- [ ] Use this GUIDE + README to make manual changes
- [ ] Ask a free coding agent for small patches using the Master Prompt

### D. API reference (quick)

- `GET /api/status` — runtime status
- `POST /api/chat` — `{message, session_id}` → agent reply
- `GET /api/messages?session_id=main` — history
- `GET/POST /api/tasks` — list/create tasks
- `PATCH /api/tasks/:id` — update status
- `GET/POST /api/automations` — list/create
- `PATCH/DELETE /api/automations/:id` — update/delete
- `GET /api/activity` — activity log
- `POST /api/notify` — send ntfy notification
- `POST /api/command` — direct tool call (power user)

All `/api/*` endpoints require `X-Friday-Key` header when `FRIDAY_API_KEY` is set.

### E. Environment variables

See `.env.example` for the full list. Key ones:
- `FRIDAY_HOST`, `FRIDAY_PORT`, `FRIDAY_API_KEY`
- `FRIDAY_LLM_PROVIDER` = `ollama|huggingface|gemini|openai|demo`
- provider-specific keys/models
- `NTFY_TOPIC`, `NTFY_SERVER`
- `FRIDAY_ALLOW_SHELL` (default false)

---

## You’re done

You now have a local-first assistant you can grow over time. Start small (tasks + notes + reminders), then add tools/integrations as you need them.

If you build something cool, open a PR. That’s how Friday gets better for everyone.