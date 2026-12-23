# 🎭 Autograph

**Transform the noise of Git commits into a structured, human-readable daily chronicle within your Obsidian Vault.**

[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![Ollama](https://img.shields.io/badge/LLM-Ollama-orange.svg)](https://ollama.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Autograph is a modular, agentic system designed to bridge the gap between your development workflow and your personal knowledge management (PKM) system. It observes your Git activity, extracts meaningful entities and relationships, and uses local LLMs to synthesize these events into beautiful, daily journal entries.

Read [the architecture and data-flow guide](docs/architecture.md) for the session
collection, bounded daily synthesis, linking, automation, and vault-sync design.
For a shorter tour with diagrams (what runs when, and what you decide by hand), see
[How Autograph turns your work into a vault](https://gist.github.com/andreasheige/90fc40e8e682db226c8c3f25fa1550be).

---

## ✨ Key Features

* **📜 The Historian (Backfiller Agent):** A self-discovering agent that recursively scans your `AUTOGRAPH_SEARCH_DIR` for Git repositories. It performs a **Deep Inspection** of every commit—analyzing not just the commit message, but the exact files changed—to extract structured entities and relationships directly into Obsidian. It is intelligent enough to ignore "noise" like `node_modules` and `__pycache__`.
* **📅 The Chronicler (Summary Agent):** An automated morning agent that aggregates all events from the last 24 hours, fetches local weather via `wttr.in`, and generates a human-readable daily journal entry.
* **🧠 LLM-Powered Synthesis:** Uses **Ollama** (default: `gemma4:26b`) to perform semantic extraction and natural language summarization locally—keeping your data private and free.
* **🛡️ Privacy First:** Everything runs locally. Your git logs, your `.env` configurations, and your LLM inference never leave your machine.
* **🔌 Obsidian-Native:** Outputs directly to your Obsidian vault in structured Markdown, ready for linking and long-term knowledge storage.

---

## 🏗️ Architecture

Autograph is built with a modular, "Agentic" architecture:

* `src/core/`: The engine. Contains the `VaultManager` (Obsidian interaction) and `Synthesizer` (Ollama interface).
* `src/agents/`: The brains. Specialized agents like the `Backfiller` and `Summary` agent.
* `config/`: The configuration layer. Environment-driven and identity-blind.
* `infrastructure/`: The deployment layer. Contains setup scripts and automation (e.g., `launchd` templates).

### 📂 The Two-Repo Strategy
Autograph operates using a clean separation between the **Engine** and the **Memory**:
* **The Engine (Code):** The logic, agents, and automation residing in your development repository.
* **The Memory (Vault):** Your Obsidian vault, acting as a version-on-controlled, structured knowledge base.

---

## 🚀 Quick Start

### Prerequisites

1.  **Ollama:** Installed and running (e.g., `ollama serve`) with the configured model available (for the default, run `ollama pull gemma4:26b`).
2.  **Python 3.9+**
3.  **An Obsidian Vault:** A place to store your chronicles.

### Installation

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/your-username/autograph.git
    cd autograph
    ```

2.  **Run the Setup Agent:**
    The built-in setup script will initialize your environment, create necessary directories, and prepare your `.env` file.
    ```bash
    ./infrastructure/setup_agent.sh
    ```

    Install the Python dependencies:
    ```bash
    python3 -m pip install -r requirements.txt
    ```

3.  **Configure your identity:**
    Open the newly created `.env` file and point it to your local paths:
    ```bash
    nano .env
    ```
    *(Set `AUTOGRAPH_VAULT_ROOT` to your Obsidian vault path and `AUTOGRAPH_SEARCH_DIR` to your projects folder.)*

4. **Enable macOS automation (optional):**
    ```bash
    ./infrastructure/install_launchd.sh
    ```
    This starts the session observer whenever you log in, runs the daily summary
    at 08:00, and runs the vault cleanup on Mondays at 09:00. The launch agents write logs to `~/.autograph/logs`. Historical
    backfill remains manual because repeating it can create duplicate history events.

    To remove the automation:
    ```bash
    ./infrastructure/uninstall_launchd.sh
    ```

### Usage

#### Run Everything
To backfill the last seven days, generate the current daily summary, and then keep
observing new sessions:
```bash
python3 run_all.py
```

Use `python3 run_all.py --help` to skip individual workflows or change the backfill
window. The session observer continues until you stop it with `Ctrl+C`.

#### 1. Backfilling History
To process your existing Git repositories and populate your vault with past activities:
```bash
python3 run_backfill.py
```

#### 2. Generating the Daily Summary
To manually trigger the daily journal generation:
```bash
python3 run_summary.py
```

#### 3. Backfilling Agent Sessions
To incorporate retained Copilot, Claude, Codex, and Pi sessions into compact daily notes:
```bash
python3 run_session_backfill.py --days 14
```
This does not create one Markdown file per session. It uses the bounded daily-note pipeline.

#### 4. Backfilling Daily Notes
To regenerate daily notes from retained local sessions and Git commits:
```bash
python3 run_daily_backfill.py --days 14 --replace-generated
```
`--replace-generated` replaces only daily notes marked as generated by Autograph; unmarked
notes are never overwritten. Without that flag, completed generated days are retained so an
interrupted import can resume. Use `--date YYYY-MM-DD --replace-generated` to regenerate a
single marked day.

Daily-note generation first filters and deduplicates local session records, groups them by
repository and session, and associates nearby commits. It then synthesizes no more than six
technical sections plus one day overview per date. This keeps the scheduled daily job bounded
and makes every section traceable to a project and, when available, a commit.

#### 5. Cleaning Up the Vault
To remove files that hold nothing worth keeping (the weekly launchd job runs this):
```bash
python3 run_vault_cleanup.py --dry-run   # list what would go, and why
python3 run_vault_cleanup.py
```
A file is removed only when a rule can say why it has no value:

- an empty `.md`, `.canvas` or `.base` file, or an untouched Obsidian canvas or base
- a legacy entity note that only lists "Observed in history on" dates
- a legacy event note whose commit subject is still in its repository's history (the repo
  must be under `AUTOGRAPH_SEARCH_DIR`), or a session fragment the daily notes replaced
- a folder that is empty, or empty once those files are gone

Everything else stays, including any note with text a person wrote. `.obsidian/`, `wiki/`
and `graphify-out/` are never looked at. Each removal is printed with its reason, and the
vault's git history keeps every removed file recoverable.

#### 6. Connecting Existing Daily Notes
To add verified agent and commit links to existing generated daily notes without invoking
Ollama:
```bash
python3 run_daily_linker.py --days 14
```

#### 7. Tagging Existing Daily Notes
To add frontmatter, vocabulary `tags` and **Related wiki** links to generated daily notes
without regenerating them or invoking Ollama:
```bash
python3 run_daily_note_retrofit.py
```
Run it again after editing `vocabulary.md` or wiki tags to refresh every note. It commits
and pushes the vault like the other workflows; `--no-sync` only writes the notes.

#### 8. Rebuilding Vault Graph Navigation
To create the stable root, daily, agent, project, and per-project index notes that connect
related vault folders:
```bash
python3 run_vault_graph_index.py
```

#### 9. Claude Desktop: Saving Conversations and Reading the Vault
Desktop chats are stored on claude.ai, not on disk, so Autograph only sees the
ones you save. `run_desktop_capture_server.py` is a local MCP server with three
tools. `search_autograph` and `read_autograph` let a chat look up your plans,
memory, daily notes, deep dives and wiki; raw capture, client folders and wiki
pages marked `origin: knowit` stay closed. `save_to_autograph` saves the chat. Say **"autograph this"** (or "save this") in a chat.
Claude summarises the conversation and the tool writes:

- a standalone note: `sessions/claudedesktop/<id>.md` in the vault
- one event in `~/.autograph/desktop-captures/<date>.jsonl`, which the daily
  backfill turns into a section that links to that note

**Setup in the Claude desktop app**

1. Settings → Developer → Edit Config. This opens
   `~/Library/Application Support/Claude/claude_desktop_config.json`. Add:
   ```json
   {
     "mcpServers": {
       "autograph-capture": {
         "command": "/usr/bin/python3",
         "args": ["/Users/<you>/Dev/autograph_refactored/run_desktop_capture_server.py"]
       }
     }
   }
   ```
   Merge this into the existing `mcpServers` object if there is one.
2. Quit and reopen the app (⌘Q, not just closing the window). The tool appears
   under the tools/connectors menu in the chat box.
3. Settings → Profile → "What personal preferences should Claude consider…", add:
   > When I say "autograph this", "save this" or "save this to Autograph", call
   > the `save_to_autograph` tool with a summary of the whole conversation:
   > findings, decisions, open questions and links to any artifacts. Set
   > `project` to the repository name when the chat is about one.
4. Optional, per Project (e.g. Research, Design), in the Project instructions:
   > At the start of a new conversation, ask once whether it should be saved to
   > Autograph. If yes, call `save_to_autograph` when we wrap up or when I say so.

Tags are checked against the vault's `vocabulary.md`: known terms are kept,
everything else lands in the note's `proposed_tags` and, if new, as an unticked
proposal in the vocabulary for you to review.

The tool replies with the note path, so you can see every save in the chat.
The first time it runs, the app asks permission to use the tool; "Always allow"
skips that afterwards.

#### 10. Importing ChatGPT Conversations
ChatGPT keeps conversations on OpenAI's servers, and it can only reach MCP servers on
the internet, so a local save tool like the one above isn't possible. Export your data
instead (ChatGPT → Settings → Data controls → Export data), then:
```bash
python3 run_chatgpt_import.py ~/Downloads/<export>.zip
```
This writes one JSONL file per conversation to `~/.autograph/chatgpt-imports` and nothing
to the vault. The next daily backfill turns conversations from its window into sections
under the **ChatGPT** agent. Only the branch each conversation ended on counts, so answers
you regenerated away are skipped, and system messages and custom instructions are
dropped. Importing a newer export updates conversations in place. To cover older days,
run `run_daily_backfill.py` with a wider `--days`; that costs one Ollama call per work unit.

Codex desktop app sessions need no setup: they're in `~/.codex/sessions` with the CLI's,
and are labelled **Codex Desktop** from the `originator` in each session file.

---

## 🛠️ Configuration (`.env`)

Autograph is entirely driven by environment variables. Never commit your `.env` file to version control.

| Variable | Description | Default |
| :--- | :--- | :--- |
| `AUTOGRAPH_VAULT_ROOT` | Absolute path to your Obsidian Vault | `~/.autograph/vault` |
| `AUTOGRAPH_SEARCH_DIR` | Where to look for Git repositories; comma-separated for several roots (`~/Dev,~/Knowit`) | `~/projects` |
| `AUTOGRAPH_PROJECT_GROUPS` | Extra folders whose repositories form one project named after the folder. Folders of clones (repos sharing a root commit, e.g. DEV/TEST/PROD checkouts) are detected without it | none |
| `AUTOGRAPH_EXCLUDE_PATHS` | Comma-separated folders kept out of the vault: their repositories, commits and session events never reach a note (for client work whose agreement doesn't cover the vault's remote) | none |
| `AUTOGRAPH_MODEL_NAME` | The Ollama model to use | `gemma4:26b` |
| `AUTOGRAPH_OLLAMA_URL` | The local API endpoint for Ollama | `http://localhost:11434/api/generate` |
| `AUTOGRAPH_OLLAMA_TIMEOUT_SECONDS` | Seconds to wait for an Ollama response | `300` |
| `AUTOGRAPH_SESSION_DRIVERS` | Comma-separated session drivers to run | `shell,copilot,claude,codex,pi` |
| `AUTOGRAPH_SESSION_LOG_FILE` | File the shell driver observes | `~/autograph_session.log` |
| `AUTOGRAPH_SESSION_CURSOR_PATH` | Persistent cursor state for agent session files | `~/.autograph/session_cursors.json` |
| `AUTOGRAPH_COPILOT_SESSION_ROOT` | Copilot CLI session directory | `~/.copilot/session-state` |
| `AUTOGRAPH_CLAUDE_SESSION_ROOT` | Claude Code session directory | `~/.claude` |
| `AUTOGRAPH_CODEX_SESSION_ROOT` | Codex CLI session directory | `~/.codex` |
| `AUTOGRAPH_PI_SESSION_ROOT` | Pi session directory | `~/.pi/agent/sessions` |
| `AUTOGRAPH_CHATGPT_IMPORT_ROOT` | Where `run_chatgpt_import.py` writes ChatGPT conversations | `~/.autograph/chatgpt-imports` |
| `AUTOGRAPH_LOG_DIR` | Where to store system logs | `~/.autograph/logs` |

The observer enables Shell, Copilot CLI, Claude Code, Codex CLI, and Pi drivers by default.
Each JSONL driver records its current position on first launch, then captures only new local
session records. It buffers them until a new commit is detected in any repository under
`AUTOGRAPH_SEARCH_DIR`, then writes a synthesized narrative to the vault.

---

## 🧪 Testing

We use `pytest` to ensure the reliability of our agents. To run the test suite:

```bash
python3 -m pytest tests/
```

## 📜 License

Distributed under the MIT License. See `LICENSE` for more information.
