# LocalAgent Relay

> Your AI. Your hardware. Your control.

## LocalAgent Relay 4.1

Check a local Codex session from your phone or use a personal GitHub Issues queue to select a local Ollama model and request text drafts. Each installation uses its own account, computer and private queue. This public repository distributes the software only. **Never post tasks, progress, tokens or outputs here.**

### Install on Linux

Use Python 3.11+, Git and the GitHub CLI. Sign in with your own account. Create a dedicated private repository with Issues enabled and no collaborators. Skip creation if you already have a suitable queue.

```bash
gh auth status
gh repo clone ddani3ll/localagent-relay
cd localagent-relay
python3 -B -m unittest -q
gh repo create my-agent-queue --private
export LOCALAGENT_REPO="$(gh api user --jq .login)/my-agent-queue"
```

Choose either feature or run both in separate terminals. Keep the worker running on a trusted computer. Each terminal needs its own environment variables.

## Live Codex progress

Run `progress.py` independently or alongside the model queue below. It observes a single local Codex CLI project, including work started directly in the terminal. It does not depend on a particular model, application or GitHub organisation. Polling Ollama alone cannot tell you whether a Codex turn is running.

### Quick start on Linux

Use Python 3.11+, a Codex CLI with [lifecycle hooks](https://developers.openai.com/codex/hooks/) and, for remote updates, GitHub CLI signed into an account with write access to a **private** repository with Issues enabled. Run these commands from this checkout. Replace the project path and repository name with your own.

```bash
project="$HOME/Projects/my-project"
python3 -B -m unittest -q test_progress
python3 -I progress.py setup "$project"
python3 -I progress.py status "$project"
python3 -I progress.py watch "$project" --repo "$LOCALAGENT_REPO"
```

1. Setup creates a project-local `.codex/hooks.json` using absolute paths. Keep it local and out of commits. It never replaces a different configuration. If you have existing hooks, use `python3 -I progress.py config "$project"` to inspect and merge the entries manually. Keep the relay checkout at the same trusted path.
2. Open a fresh Codex session at the exact project root. Use `/hooks` to inspect and trust the local commands. Run a new turn. Monitoring starts with new events and does not replay earlier terminal activity.
3. Leave the watcher running. It prints the private **LocalAgent Relay | Codex progress** issue URL. Refresh that issue to see updates. No queue worker or model restart is required. Run just `status` for a local snapshot without GitHub.
4. Stop publishing with Ctrl+C. Disable the hooks in Codex to stop local collection. Existing issue history remains on GitHub.

For optional labels, append `--model local:32k --filename example.py` to `status` or `watch`, using exact model tags and file basenames. Repeat each flag as needed. Only explicitly listed matches are displayed. Use non-sensitive labels.

### Reading the panel

- Each update shows UTC time, last observed activity, elapsed time, tool count, model requests, approvals, compactions and observed errors. **Completed turn** means Codex ended a turn. Check the result separately.
- The latest prompt selects the tracked session. Use one session per project. Concurrent tools can change which phase appears last. A permission request indicates the last observed event, not permission to act.
- Recognised pytest summaries supply pass counts. Unrecognised output stays unknown. File counts cover distinct targets inferred from supported patch and shell redirection operations, up to 1,000. They are not a Git diff. Four consecutive identical tool commands flag a possible loop, not proof of one.
- A long generation can go quiet. After 180 seconds without events, active work shows **No recent events**. The watcher normally updates every 30 seconds and backs off on connection errors. Treat a panel older than 90 seconds as offline.
- The local hook processes event data in memory, saves counters, timestamps and hashed identifiers in a private per-project directory under `~/.local/state/localagent-relay/`, and makes no network calls. Events over 4 MiB are skipped. The publisher sends a project marker, status metadata and explicitly allowed labels. It never posts raw prompts, commands, file contents, transcripts or tool output. Everyone with queue access can read the panel.
- Each update checks repository visibility and edits only a matching, owner-authored issue. Keep the repository private. A missing panel among 100 open items requires manual review. Closing the issue while the watcher is running can create a replacement.

## Optional Ollama queue

Start Ollama locally and check the exact installed tags with `ollama list`. Set a comma-separated list of allowed local GGUF tags. No models are enabled by default. Replace the example tag before starting.

```bash
export LOCALAGENT_MODELS='example:local'
python3 -B relay.py
```

The worker uses `http://127.0.0.1:11434` by default. Use `LOCALAGENT_URL` for a trusted private endpoint. Keep Ollama off the public Internet. The worker makes outbound requests and needs no inbound port. It requires a personal private repository owned by the signed-in account. Check **LocalAgent Relay | Model queue** in that repository. Polling normally takes place every 60 seconds and pauses during generation.

From your phone, create an issue in your private queue under your own account. Use the exact title below.

| Title | Issue body | Result |
| --- | --- | --- |
| RELAY START | Exact allowed installed model tag | Load and select a model for text requests |
| RELAY CHECK | Empty | Check for an OK reply and close on success |
| RELAY DRAFT | Prompt, up to 4,000 characters | Post a text draft as a private comment for review |
| RELAY TASK | Prompt, up to 4,000 characters | Save output on the worker and close on success |
| RELAY STOP | Exact allowed model tag | Unload the model and pause if selected |
| RELAY TEST | Empty | Run the configured pytest snapshot with bubblewrap |

For START, STOP and TEST, check the action and digest, then copy the exact `APPROVE ...` line into a new comment within 15 minutes. Expired requests need a new issue. Only the signed-in owner's issues and confirmations qualify. The confirmation uses the same account, so protect it accordingly. Start with RELAY START, confirm it, then try RELAY CHECK. Text jobs require a selected model. No shell commands are accepted from issues. Drafts cannot edit your project or start a Codex turn.

### Optional project tests and local review

Remote tests are disabled until you set both variables before starting the worker. List every necessary source, test and configuration file explicitly. Use a trusted project with pytest in its own `.venv` and bubblewrap installed on the host.

```bash
export LOCALAGENT_PROJECT="$HOME/Projects/my-project"
export LOCALAGENT_FILES='app.py,tests/test_app.py,pytest.ini'
python3 -B relay.py
```

Only present listed files are copied. Compare coverage with your full suite. A missing dependency can make a run incomplete. In a separate shell with the same settings, `python3 review.py` runs a local review against HEAD and prints a diff if changed. One-off review runs pytest without bubblewrap. Use only with trusted code. The optional `--watch` mode uses bubblewrap. **Adding --send uploads selected diffs and test counts to the private queue.** Inspect locally first. Filtering can miss sensitive information.

### Privacy and upgrades

Keep the queue private with no other writers. GitHub stores issue bodies, comments and history. The model sees the supplied prompt and system instructions. The queue reports timestamps, host CPU/RAM, selected and available model tags and loaded model VRAM. Drafts and receipts live under `~/.local/state/localagent-relay/queues/`. Stop with Ctrl+C. Stop the worker before changing repository access.

Earlier project-specific workers use different filenames, settings, issue titles and state. Keep your old checkout separate, use a new private queue for migration and select the model again. The v4 progress watcher is unchanged. Do not run multiple workers on the same queue.
