# FreeHand

[FreeHand](https://github.com/microsoft/FreeHand) (MIT, PyPI `freehand-ai`) runs through its
headless command, `freehand -p - --json`. Each turn starts one process: the task is read from
standard input, and the process prints one JSON event per line until the model replies. The
conversation stays in the task's folder, under `.harness/home/.freehand/sessions/`.

**Status: opt-in and still qualifying.** The pinned version, 0.1.5, has been measured against a
scripted stand-in for a provider; no turn with a real model has run. The last section says which
is which.

## What it is

One agent loop with one tool. FreeHand gives its model `bash` and nothing else: files are read
and edited with shell commands, and the model also edits its own context. Upstream calls itself
alpha, and every release so far is a prerelease.

## Connections

Use an OpenAI, Azure Foundry, OpenRouter, Vercel, LLMTR, TokenRouter, HarnessRouter, Anthropic or
Google connection, or a custom endpoint in the OpenAI chat format. Whichever you choose, the
runner drives FreeHand's `openai-chat` provider, which posts to `<base>/chat/completions`.

FreeHand can also speak the Responses API and Anthropic Messages. The runner does not use them:
FreeHand stores a conversation in the format of the wire it started on, so a conversation that
changed wire with its model could not be continued. One wire keeps a model switch inside one
conversation.

Every provider call goes through the loopback relay. FreeHand is told to read its key from
`HR_FREEHAND_API_KEY`, which holds the relay's placeholder; the connection's key stays in the
runner.

The catalog starts with `claude-sonnet-5.5` and `claude-sonnet-5`, and grows as models are measured
on it.

## What it takes from a harness

| | |
|---|---|
| Instructions | The workspace's `AGENTS.md`. FreeHand reads it only in a folder marked trusted, which the runner does for the task's workspace before every turn. It sends the file once, when a conversation starts; after an edit, a continued conversation is handed the current file ahead of its message. |
| Skills | Written to `.harness/home/.freehand/skills/`, FreeHand's own skills folder. The model is told each skill's name and description and reads the rest when it uses one. |
| MCP servers | Registered in FreeHand's settings: stdio and streamable HTTP directly, SSE through the runner's bridge. **They are not tools of the model.** The model is told the servers' names and calls one by running `freehand mcp call <server> <tool>` in `bash`, so a turn's record shows a `bash` call where another base shows the server's tool by name. |
| Tool switches | None. `bash` is the agent's only tool and FreeHand has no setting that withholds it, so the console offers no switch for this base. A tool a harness names as disabled is asked off in the instructions, not blocked. |
| Usage | Counted by the relay. FreeHand's own result reports the conversation's running totals, not the turn's. |

## Installation

FreeHand is opt-in. Add `freehand` to `HR_BACKENDS` to install `freehand-ai` 0.1.5 into its own
virtual environment, from a lock that pins every distribution by version and SHA-256
(`docker/locks/freehand.lock.txt`, 23 distributions). The installer runs `freehand --version` and
refuses an install that reports another version.

`HR_FREEHAND_VERSION` installs another version, without the lock's verification. The runner reads
event schema 1 and refuses a FreeHand that prints another schema, with that as the turn's reason.

## Limits

- **No sandbox or approval of its own.** FreeHand runs what the model writes. The boundary is the
  session's own, as for every base here.
- **Linux and macOS only** upstream. The image is Linux.
- **An alpha upstream.** A new version is a new measurement: the pin moves only with the tests
  and the live runs that go with it.

## Measured and not measured

Measured on 2026-12-14, on 0.1.5 installed from the lock, against a scripted stand-in for a
chat-completions provider (no model, no network). The captured streams are the tests' fixtures,
`runner/tests/fixtures/freehand/`.

- The lock installs and `freehand --version` reports 0.1.5 (arm64).
- A turn posts to `<base>/chat/completions` with the relay's placeholder, declares one tool
  (`bash`), and carries the workspace's `AGENTS.md`, each skill's name, description and path, and
  the MCP servers' names.
- A second process continues the conversation at a rewritten address, with its history, and takes
  a new `--model`.
- An edited `AGENTS.md` does not reach a continued conversation by itself: the request still
  carried the first copy. This is why the runner hands the current file over as a note.
- A stored session runs its commands in the working directory it stored. The runner rewrites it
  before a resume; without that, a workspace restored at another path ran in the old one. With it,
  the commands ran in the new path and found the task's files.
- FreeHand runs each command in a login shell, which resets `PATH` on the image: a tool on the
  turn's `PATH` was not found. The runner puts the `PATH` back through `~/.bash_profile` in the
  session's home, and the same tool was then found.
- FreeHand's own folder is not on a turn's `PATH`, so it names itself to the model by its
  interpreter's full path, and an MCP call spelled that way reached the server and returned its
  result.
- A command's result ends with `[exit <code>, <seconds>s]`; a non-zero code is recorded as an
  error result.
- Stopped with SIGINT in the middle of a command, FreeHand exits 130 within a second and leaves no
  command running; killed outright, it leaves the command behind. The runner's stop (the group
  stopped, descendants killed by parent pid, the group killed) left none. The next turn continued
  the conversation in every case.
- A refused key ends the turn as an error with the provider's status and message.
- The result's `usage` is the conversation's running total.

Each step above that the runner performs (the settings file, the rewritten session, the
`.bash_profile`, the stop) was done by hand in the measurement, as the runner's code does it; the
runner itself has not driven FreeHand yet.

Not yet measured: any turn with a real model; a turn through the runner and the relay; every step
of `docs/harness-verification.md`; the support matrix columns.
