[English](README.md) | [Italiano](README.it.md)

# Antigravity Live Intelligence

![Dashboard preview (demo data)](docs/screenshot.jpg)

Local real-time dashboard to monitor Google Antigravity usage (sessions, input/output/cache tokens, tools, models) and export your conversations into **clean, portable Markdown**.

## Features
- **Zero dependencies:** lightweight local HTTP server built purely on the Python standard library.
- **Live telemetry (`/api/stats`):** auto-refreshes every 3 seconds, with daily/weekly/monthly breakdowns, projects, real detected models, and a live delta counter since reset.
- **Clean Markdown Export (`⬇ MD` — `/api/export-md`):** one-click export for a **single session**, a **time period** (day/week/month), or an **entire project's history** into readable `.md` with YAML frontmatter.
  - Reads `transcript_full.jsonl` deterministically at **0 tokens** (zero truncation).
  - Strips all technical noise (tool calls, terminal output, thinking logs) while keeping 100% of your prompts and final responses intact.
  - Portable anywhere: Obsidian, Notion, Git docs/PRs, or as clean context for other LLMs.
- **⚡ Live Flow (`/flow`):** real-time Mission Control view powered by Server-Sent Events (`/api/events`) with Canvas 2D animations of model turns and tool calls.
- **Bilingual IT / EN interface** and `--demo` mode with synthetic data.
- **100% local:** reads `~/.gemini/antigravity` on your machine — no data ever leaves your PC.
- `antigravity_stats.py`: generates a standalone static HTML report.

## Requirements
Python 3.8+ and Google Antigravity used at least once.

## Quick Start
```bash
python antigravity_live_server.py
```
Open your browser at http://localhost:4242 (Live Flow at http://localhost:4242/flow).

Useful options:
```bash
python antigravity_live_server.py --port 8080   # custom port
python antigravity_live_server.py --demo        # launch with demo data
python antigravity_stats.py                     # generate static HTML report
```

## Privacy
Everything stays local. Exported files (`.md` digests and the static `antigravity_dashboard.html` report) contain your prompts and project names: do not publish them.

## Changelog
See [CHANGELOG.md](CHANGELOG.md).

## License
MIT
