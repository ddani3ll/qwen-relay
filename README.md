# LocalAgent Relay

> Your AI. Your hardware. Your control.

LocalAgent Relay v3 lets you use a private GitHub Issues queue from your phone to select a local Ollama model, request text drafts and run a fixed test suite for a local Python project.

**This public repository contains the tool. Keep tasks and results in the private queue.** Model inference runs locally. GitHub stores issue descriptions, posted drafts and status reports. Anyone with access to the queue can read them.

## Before you start

**Version 3 is configured for one installation.** Before using a fork, review the owner check in `verify()` and the `REPO`, `ROOT`, `OUT`, `STATUS` and `FILES` constants in `qwen_relay.py`. The queue must be private and the project directory must exist. Check the project-specific paths in `review.py` before enabling test reports. Cloning this repository alone does not configure a new installation.

On Kali Linux, use Python 3.11 or later, GitHub CLI with access to the private queue, and a trusted local Ollama server. Check the signed-in account with `gh auth status`.

The default Ollama address is `http://127.0.0.1:11434`. If Ollama runs on a Windows host, replace HOST with its address on a trusted local network. HTTP traffic is unencrypted.

```bash
export QWEN_RELAY_URL=http://HOST:11434
```

The default model allowlist is `qwen4-codex:32k,qwen4:35b-a3b`. To select other compatible local GGUF text models, set `QWEN_RELAY_MODELS` before startup to a comma-separated list of installed names with tags and no spaces. Models must support a 32K context and `think=false`. Relay checks local tags and digests. It does not install models.

## Start v3

Stop any previous monitor with Ctrl+C. From the repository directory, run the offline tests and start one monitor on one machine.

```bash
python3 -B -m unittest -q && python3 -B relay_v3.py
```

Keep the terminal open. In the private queue, open the status issue named by `STATUS` and look for **Monitor v3** and a recent UTC timestamp. The monitor checks the queue every minute. Longer operations can delay the next check. CPU and RAM refer to Kali. VRAM is memory Ollama allocated to a model. The monitor does not measure Windows host CPU or GPU utilisation.

## Control the relay from your phone

On first launch, v3 pauses text tasks until you select a model. **Review open issues before starting a model.** Previously queued text requests can run without another confirmation. The selected model persists across restarts and can reload on the next request after it leaves memory.

Create an issue as the queue owner. Use the exact title and body below.

| Issue title | Issue body | Action after confirmation |
| --- | --- | --- |
| `RELAY START` | Exact installed model tag, for example `qwen4-codex:32k` | Load the model with a ten-minute keep-alive and select it after verifying it is running. |
| `RELAY STOP` | Exact installed model tag | Unload the model and pause text tasks if it was selected. An answer already in progress can finish. |
| `RELAY TEST` | Leave empty | Run the project tests on an isolated copy using bubblewrap and post aggregate results only. |

1. Check the action and the model name or project snapshot identifier in the relay comment.
2. To approve, copy the exact confirmation line starting with `ZATWIERDZAM` into a new comment on the same issue within 15 minutes. Do not edit a comment to approve. To cancel, close the issue before approval.
3. Wait for the result. If the request expires, the version changes or the issue is edited, close it and create a new one. After an interruption, check the current state before retrying. Keep the local state directory intact so a recorded attempt is not repeated automatically after a restart.

Control requests skip unsupported names, pull requests, issues from other authors and threads with 100 or more comments. Isolated tests require a trusted project, its `.venv` and working `bwrap`. If isolation is unavailable, the relay skips the tests.

The confirmation step prevents accidental actions. Anyone controlling the owner account can also approve them. Keep access tokens and account credentials private.

## Request a draft

The following titles are literal v3 commands retained for compatibility. Use the issue body for a task of up to 4,000 characters. These requests do not require a confirmation code.

| Issue title | Result |
| --- | --- |
| `QWEN CHECK` | Check for an OK response and close the issue on success. |
| `QWEN TASK` | Save the answer locally and close the issue. Create a new issue for each new task. |
| `QWEN DRAFT` | Save a local draft, post it for review if the filter permits and leave the issue open. |

Find local results in the local directory configured by `OUT`. If posting is withheld, inspect the matching file in `drafts-v2/` locally. Reference the issue number and draft version when reviewing a result.

The model receives the task text. Relay does not run shell commands from issues, execute generated answers, edit project files or deploy changes. Review and integration are manual. Use synthetic examples only. Keep secrets and personal information out of prompts and reports. The draft filter cannot detect every sensitive value.

## Offline tests and legacy mode

Run `python3 -m unittest -v` from the repository directory for detailed offline test results. Tests use simulated GitHub and Ollama responses and temporary output directories.

For the legacy v2 text monitor, stop v3 and run `python3 qwen_relay.py`. Both versions share a lock and state directory. The v2 monitor uses `qwen4-codex:32k` and checks up to 100 recently updated open issues and pull requests every five minutes. It skips pull requests and other authors. Its status report includes UTC time, model loading status and the sizes and modification times of the two monitored files. Stop it with Ctrl+C.

## Optional project review

Run `review.py` alongside the monitor from the repository directory on Kali. Use it only with a trusted project. It accepts no commands from GitHub or the model.

| Command | Behaviour |
| --- | --- |
| `python3 review.py` | Preview a report locally without contacting GitHub. |
| `python3 review.py --send` | Run a one-off check and send the report to the private queue. |
| `python3 review.py --send --watch` | Check immediately and then every five minutes. Stop with Ctrl+C. |

**Review both files before enabling uploads.** Reports include changes to the two monitored Python files relative to HEAD, including staged changes and new files. Before the first commit, the baseline is empty. New files appear in full. No difference means no issue.

One-off tests run with your user permissions. Watch mode uses bubblewrap with networking disabled and restricted file access. It requires working user namespaces, system Python under `/usr` and a project `.venv`. If isolation fails, the report can include a diff marked `INCOMPLETE`. Watch mode never retries without isolation.

Pytest runs on a temporary copy of Python modules, tests and selected configuration files. The database and reports are excluded. The timeout is 120 seconds and third-party plugin autoloading is disabled. Code and test results are not sent to Ollama.

A review issue includes the snapshot identifier and aggregate JUnit XML results, without raw logs. `CHECK` requires review and `INCOMPLETE` indicates a partial result. A passing run does not establish full test coverage.

The script withholds reports for snapshots that change during testing, symbolic links, certain secret patterns or diffs larger than 48,000 bytes. A local marker and comparison against the last 100 issues reduce duplicates. Review the issue number and snapshot version before deciding. Approval does not apply or deploy changes.
