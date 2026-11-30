# Changelog

All notable changes to this project will be documented in this file.

## [1.1.2] - 2026-11-30
### Fixed
- **Counter Since Reset (`?since=`):** replaced the `localStorage` global-totals subtraction (which could stall at `+0` once the 250-session sliding window rotated out older high-token sessions) with exact server-side per-step `created_at >= since` aggregation via `/api/stats?since=<ms>`.

### Changed
- **Model buckets:** removed the deprecated `Argon` bucket from the Counter Since Reset and backend bucket aggregation, switching the card layout to 2 columns (`Gemini` and `Claude/GPT`).

## [1.1.1] - 2026-11-27
### Fixed
- **Per-step timestamp aggregation (`created_at`):** daily, weekly, monthly, and rolling-window (`5h`, `Today`, `7d`) token counters now aggregate each transcript turn by its actual `created_at` timestamp instead of assigning the entire session history to `last_modified_time`. Reopening, closing, or resuming an older chat no longer inflates today's usage with previous days' tokens.
- **Local timezone conversion:** UTC timestamps from `conversation_summaries.db` and `transcript.jsonl` are now converted to the machine's local timezone.

## [1.1.0] - 2026-11-26
### Added
- **Clean Markdown Export (`⬇ MD` / `/api/export-md`):** one-click lossless export for a single session (`?id=`), a time period (`?period=daily|weekly|monthly&key=`), or an entire project (`?project=`).
  - Reads `transcript_full.jsonl` (zero truncation, zero tokens) and strips tool calls, terminal output, thinking logs, and system metadata.
  - Outputs portable Markdown with YAML frontmatter ready for Obsidian, Notion, Git docs, or other LLMs.
- **Live Flow / Mission Control (`/flow` & `/api/events`):** real-time SSE stream with Canvas 2D visualization of model turns and tool calls.
- **Delta Counter Since Reset:** live token delta tracker split by model family (`Gemini`, `Argon`, `Claude/GPT`) with `localStorage` baseline.

## [1.0.0] - 2026-11-21
### Added
- Initial release of Antigravity Live Intelligence (`antigravity_live_server.py` + `antigravity_stats.py`).
- Real-time local telemetry dashboard (`/api/stats`), daily/weekly/monthly aggregation, project and real-model breakdown.
- Bilingual **IT / EN** UI switcher, `--port` option, and `--demo` mode with synthetic data.
