# FreeHand 0.1.5, captured

Each file is the standard output of one `freehand --json … -p -` process, unchanged, captured on
2026-12-14 from `freehand-ai` 0.1.5 installed from `docker/locks/freehand.lock.txt`. The model was
a scripted stand-in for a chat-completions provider on loopback, so the streams show FreeHand's
events and not any model's behaviour.

| File | The run |
|---|---|
| `first_turn.ndjson` | A new session: one command, then an answer in two text deltas. |
| `resumed_turn.ndjson` | The same session continued by a second process. Its `usage` is the session's running total. |
| `failed_commands.ndjson` | Two commands that exit 127, then an answer. |
| `refused_key.ndjson` | The provider answers 401. |
| `stopped_in_a_command.ndjson` | SIGINT while a command runs: the stream ends with no `result`; the process exits 130. |
