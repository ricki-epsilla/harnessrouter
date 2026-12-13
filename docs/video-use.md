# video-use as an add-on: review and design

**Status: a plan. Nothing here is built or measured yet.** This page records what was read of
[video-use](https://github.com/browser-use/video-use), the conclusion, and the design for
offering it on existing harnesses. It was read at commit `43cfc56` (2026-10-08); nothing was run.

## Conclusion

video-use is a tool, not a harness: it has no agent loop of its own. It is one Agent Skill (a
`SKILL.md` and six Python scripts) that an agent with a shell follows to edit footage. It fits
here as a **plugin package attached to an existing harness**, with upstream's files used as they
are. No base is added and no gateway or runner code is needed for a first version.

## What was read

| | |
|---|---|
| License | MIT |
| Activity | 32.3k stars, created 2026-04-12, last push 2026-10-08, feature commits through 2026-09 |
| Contents | `SKILL.md` (the editing rules and process), `install.md`, `helpers/` (six scripts, about 2,100 lines), a vendored `skills/manim-video/` |
| What it does | Transcribes the user's footage, packs the transcripts into one text file the model reads, cuts on word boundaries with ffmpeg, grades, burns subtitles, checks its own render, and writes `edit/final.mp4` |
| Models | None of its own. The harness's model does the reasoning. It calls no video generation model and needs no GPU |
| Outside service | ElevenLabs Scribe, for word-level transcripts (`helpers/transcribe.py` posts to `api.elevenlabs.io/v1/speech-to-text` with `ELEVENLABS_API_KEY`) |
| Python packages | `pyproject.toml` declares `requests`, `librosa`, `matplotlib`, `pillow`, `numpy`. The helpers import only `requests`, `numpy` and `pillow` |
| System tools | `ffmpeg` and `ffprobe` (required); `yt-dlp` (optional, Unlicense) |
| Optional animation engines | Installed by the agent on first use, per animation: HyperFrames (Apache-2.0), Manim (MIT, needs LaTeX), **Remotion (not an open-source license; companies need a paid license)**, or plain PIL |

## How it lines up with what is already here

| Need | What exists |
|---|---|
| A package format | A UHP plugin is an Agent Plugins package: `plugin.json` and `skills/<name>/SKILL.md`. video-use's `SKILL.md` is already an Agent Skill |
| Taking upstream's files unchanged | A harness skill may name `source: {url, ref, path}` (0.44.5); the stored skill is the folder's files plus the commit the ref resolved to |
| ffmpeg and fonts | In the image when built with `WITH_MEDIA=1` (the default): ffmpeg, DejaVu Sans, Noto Sans CJK |
| The ElevenLabs key | The harness's `env` field gives a skill its variables: a literal, or `vault:<ref>` for a token stored with `PUT /v1/mcp-secrets/{ref}` and `{"env": true}` |
| Ask, confirm, then edit | The skill's process is ordinary follow-up turns in one task |
| Getting the film out | `edit/final.mp4` is a file of the task, listed and downloadable like any other, up to 64 MiB (`HARNESS_RESP_MAX_FILE_BYTES`) |

## Limits to state, and what the design does about each

1. **Footage must be uploaded, and an upload is capped at 25 MiB** (`HARNESS_UPLOAD_MAX_BYTES`).
   Raw takes are usually larger. A self-hosted instance can raise the cap. This is the main
   practical limit and the page for this add-on says so first.
2. **Sub-agents.** The skill tells the agent to build animations in parallel with Claude Code's
   `Agent` tool. A base without that tool builds them one after another. Nothing else in the
   skill depends on it.
3. **Upstream's install step writes the key to `.env`.** Here the key belongs in the harness's
   `env`, so it is never in the task's folder or its checkpoint. The package adds one short
   instruction that says the key is already in the environment and `install.md` is not to be run.
4. **Remotion's license.** The package ships no animation engine. The page names Remotion's terms
   and leaves that choice to the person.
5. **Subtitle font.** The default style names Helvetica, which the image does not have; ffmpeg
   falls back to another face. To be looked at in the first render.
6. **Not known from reading:** whether the task's sandbox has `numpy` and `pillow`, and whether it
   can reach ElevenLabs. Both are measured before anything else.

## Design

**Our call, from the points above:** a plugin package, upstream pinned by commit, the person's own
ElevenLabs key.

- **Package.** A folder `plugins/video-use/` in this repository: a `plugin.json` (name, version,
  MIT, upstream's address and the pinned commit), and `skills/video-use/` holding upstream's
  `SKILL.md` and `helpers/` exactly as they are at that commit, with upstream's `LICENSE`. A
  script fetches the pinned commit and checks every file's digest, so an upgrade is one changed
  commit and one changed digest list, and nothing is edited by hand.
- **What we add.** One file in the package beside upstream's: the instruction of point 3, and the
  25 MiB note. Upstream's files are not changed.
- **Where it is offered.** As a package a person installs on a harness (the console's "Install
  from folder", or `PUT /v1/harnesses/{id}` with the plugin), with a recipe in the self-hosting
  guide. The console's Plugins catalog is for connected services with their own credentials and
  tools, which this is not, and the image's built-in skills are on for every harness. Neither is
  the place for a first version.
- **Transcription.** The person's own ElevenLabs key through the harness's `env`. A
  speech-to-text tool on the media server, so the instance's own connection would serve it, is a
  larger change and is left for later.
- **Bases.** Claude Code (what upstream demonstrates), then Codex and Hermes.

## Test plan

Each on a fresh self-hosted instance, one base at a time, with one short clip under 25 MiB:

1. The package installs; the harness lists one skill and nothing under `skipped`.
2. The helpers run in the task's sandbox: `timeline_view.py --help`, `ffprobe -version`.
3. Transcription returns word-level JSON with the key from `env`; the key is in no file of the
   task.
4. One edit, start to finish: inventory, the proposed strategy, a confirming follow-up, and
   `edit/final.mp4` with the expected duration, cuts on word boundaries and burned subtitles.
5. A second follow-up changes the cut without transcribing again.
6. A clip over the cap is refused with the size named.

Recorded per base: pass or fail of each step, the model, turn times, and what the base did where
the skill asks for a sub-agent.

## Not decided

- Whether the package belongs in this repository or is only a documented recipe that names
  upstream by `source`.
- Whether to raise the default upload cap, or to give footage another way in.
