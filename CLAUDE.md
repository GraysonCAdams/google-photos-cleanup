# gpclean — Claude Code Project Guide

## Architecture

Two-component system: Python backend (FastAPI) + Chrome extension (TypeScript).
Everything runs locally — no cloud dependencies.

### Backend (`backend/`)
- **Entry point**: `gpclean/server.py` — FastAPI app + Click CLI (`gpclean serve`, `gpclean stats`)
- **Config**: `gpclean/config.py` — Pydantic Settings, all vars prefixed `GPCLEAN_`
- **Database**: `gpclean/db.py` — SQLite with WAL, stored at `~/.gpclean/gpclean.db`
- **Analysis pipeline**: `gpclean/analysis/pipeline.py` orchestrates 4 tiers:
  - Tier 1 (`tier1_opencv.py`): blur, exposure, resolution, screenshot detection
  - Tier 2 (`tier2_dedup.py`): perceptual hash dedup with imagehash
  - Tier 3 (`tier3_iqa.py`): TOPIQ + NIMA via pyiqa (optional dep)
  - Tier 4 (`tier4_vlm.py`): Qwen2.5-VL-3B via mlx-vlm (optional dep, Apple Silicon)
- **Dashboard**: Jinja2 templates in `gpclean/dashboard/`, served at `/dashboard`

### Extension (`extension/`)
- **Build**: esbuild (`npm run build`), output to `extension/dist/`
- **Content script** (`content.ts`): orchestrates scanning on photos.google.com
- **Page bridge** (`page-bridge.ts`): MAIN world script to extract auth tokens
- **API client** (`api/batchexecute.ts`): Google Photos internal RPC protocol
- **Overlay** (`overlay/`): color-coded badges on the photo grid
- **Popup** (`popup/`): extension popup with scan controls and stats

## Commands

```bash
make setup          # Create venv + install deps + npm install
make dev            # Build extension + start backend
make build          # Build extension only
make serve          # Start backend only
make clean          # Remove artifacts

# Tests
cd backend && .venv/bin/python -m pytest
cd backend && .venv/bin/python -m pytest tests/test_tier1_opencv.py -v  # single file
```

## Conventions

- **Commits**: Conventional Commits (`feat`, `fix`, `refactor`, `chore`, `test`, `docs`)
- **Python**: 3.11+, type hints, Pydantic models for all API contracts
- **TypeScript**: strict mode, no runtime deps (vanilla DOM APIs)
- **Optional deps**: tiers 3-4 use extras (`pip install .[iqa]`, `pip install .[vlm]`), guarded by feature flags in pipeline.py
- **No cloud calls**: all analysis runs locally. Backend binds to 127.0.0.1 only
- **User data**: never committed — database, thumbnails, and model weights are gitignored

## Data flow

1. Extension extracts auth tokens from `WIZ_global_data` on photos.google.com
2. Extension enumerates library via internal batchexecute RPC
3. Batches of 50 photos sent to backend `/api/analyze/batch/with-thumbnails`
4. Backend runs tiered pipeline, persists results to SQLite
5. Extension polls for results and renders overlay badges
6. User reviews via dashboard or overlay, then triggers trash via extension

## Key design decisions

- Google Photos API was gutted March 2025 — Takeout + browser automation is the only path
- Tiered pipeline allows fast results (tier 1-2) with optional deep analysis (tier 3-4)
- Extension uses Google's internal batchexecute protocol (same as web UI)
- All deletion goes to Google's trash (60-day recovery window)
