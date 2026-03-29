# gpclean

**AI-powered local tool to clean up your Google Photos library.**

Google Photos [gutted their API](https://developers.google.com/photos/support/updates) on March 31, 2025 — third-party apps can no longer read your existing library or delete photos. gpclean works around this by combining a Chrome extension with a local AI analysis backend to help you identify and remove low-quality, duplicate, and unwanted photos entirely on your own machine.

## How it works

```
Google Photos (browser)
        │
        ▼
┌─────────────────┐     ┌──────────────────────────────┐
│ Chrome Extension │────▶│  Local Backend (FastAPI)      │
│                  │     │                               │
│ • Enumerates     │     │  Tier 1: OpenCV heuristics    │
│   library        │     │  Tier 2: Perceptual dedup     │
│ • Sends batches  │     │  Tier 3: TOPIQ + NIMA IQA     │
│ • Overlays       │     │  Tier 4: Vision LLM (mlx-vlm) │
│   classifications│     │                               │
│ • Trash deletion │◀────│  SQLite + Review Dashboard    │
└─────────────────┘     └──────────────────────────────┘
```

1. **Extension** runs on `photos.google.com`, enumerates your library via Google's internal RPC API, and sends photo metadata + thumbnails to the local backend
2. **Backend** runs a 4-tier analysis pipeline — from fast heuristics to optional neural quality models — and classifies each photo as **keep**, **delete**, **maybe**, or **duplicate**
3. **Dashboard** at `localhost:8787` lets you review classifications and override decisions before anything is deleted
4. **Extension overlay** shows color-coded badges on the photo grid so you can see classifications in context
5. **Deletion** is user-initiated — the extension moves marked photos to Google's trash (recoverable for 60 days)

## Analysis tiers

| Tier | Method | What it catches | Required |
|------|--------|----------------|----------|
| 1 | OpenCV | Blurry, over/underexposed, tiny, screenshots | Yes |
| 2 | Perceptual hash | Near-duplicate photos | Yes |
| 3 | TOPIQ + NIMA | Low technical/aesthetic quality | Optional (`pip install .[iqa]`) |
| 4 | Qwen2.5-VL-3B | Subjective retention value via vision LLM | Optional (`pip install .[vlm]`) |

Tiers 3 and 4 use GPU acceleration on Apple Silicon (MPS). The pipeline degrades gracefully — you get useful results with just tiers 1-2.

## Requirements

- Python 3.11+
- Node.js 18+ (for building the extension)
- Chrome or Chromium-based browser
- macOS recommended (Apple Silicon GPU acceleration for tiers 3-4)

## Quick start

```bash
# Clone and setup
git clone https://github.com/GraysonCAdams/google-photos-cleanup.git
cd google-photos-cleanup
make setup

# Start the backend + dashboard
make dev
```

Then load the extension in Chrome:
1. Go to `chrome://extensions`
2. Enable "Developer mode"
3. Click "Load unpacked" and select the `extension/dist/` directory
4. Navigate to `photos.google.com` and click the extension popup to start scanning

## Project structure

```
├── backend/
│   ├── gpclean/
│   │   ├── server.py          # FastAPI app + CLI
│   │   ├── config.py          # Pydantic settings (GPCLEAN_ env vars)
│   │   ├── models.py          # Data models
│   │   ├── db.py              # SQLite persistence
│   │   ├── analysis/
│   │   │   ├── pipeline.py    # Tier orchestrator
│   │   │   ├── tier1_opencv.py
│   │   │   ├── tier2_dedup.py
│   │   │   ├── tier3_iqa.py
│   │   │   └── tier4_vlm.py
│   │   └── dashboard/         # Jinja2 review UI
│   └── tests/
├── extension/
│   └── src/
│       ├── content.ts         # Main content script
│       ├── service-worker.ts  # Background worker
│       ├── page-bridge.ts     # Token extraction
│       ├── popup/             # Extension popup UI
│       ├── overlay/           # Photo grid overlay
│       └── api/               # Google Photos internal API
└── Makefile
```

## Configuration

All backend settings use the `GPCLEAN_` prefix and can be set via environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `GPCLEAN_DB_PATH` | `~/.gpclean/gpclean.db` | SQLite database location |
| `GPCLEAN_HOST` | `127.0.0.1` | Server bind address |
| `GPCLEAN_PORT` | `8787` | Server port |
| `GPCLEAN_BLUR_THRESHOLD` | `50.0` | Laplacian variance threshold |
| `GPCLEAN_VLM_ENABLED` | `false` | Enable tier 4 VLM analysis |
| `GPCLEAN_VLM_MODEL` | `mlx-community/Qwen2.5-VL-3B-Instruct` | VLM model ID |

## Privacy & security

- **100% local** — no cloud API calls, no telemetry, no data leaves your machine
- Backend binds to `127.0.0.1` only (not accessible from network)
- Auth tokens are extracted at runtime by the extension and never persisted
- Database and thumbnails stored in `~/.gpclean/` (gitignored)
- Deletion moves photos to Google's trash (recoverable for 60 days)

## Development

```bash
make setup          # Install Python venv + npm deps
make build          # Build extension only
make serve          # Run backend only
make dev            # Build extension + run backend
make clean          # Remove build artifacts and venv

# Run tests
cd backend && .venv/bin/python -m pytest
```

## License

MIT
