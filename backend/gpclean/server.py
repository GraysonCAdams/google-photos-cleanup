import time
from pathlib import Path

import click
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import settings
from .db import (
    get_duplicate_groups,
    get_photo,
    get_photos,
    get_stats,
    init_db,
    set_user_override,
    update_scores,
    upsert_photos,
)
from .models import (
    AnalyzeBatchRequest,
    AnalyzeBatchResponse,
    OverrideRequest,
    PhotoScore,
    StatsResponse,
)

app = FastAPI(title="gpclean", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Dashboard templates and static files
_base = Path(__file__).parent / "dashboard"
templates = Jinja2Templates(directory=str(_base / "templates"))
templates.env.globals["max"] = max
templates.env.globals["min"] = min
app.mount("/static", StaticFiles(directory=str(_base / "static")), name="static")


_log_file = Path(settings.data_dir) / "extension.log"


@app.on_event("startup")
async def startup():
    init_db()
    _log_file.parent.mkdir(parents=True, exist_ok=True)
    _log_file.write_text("")  # clear on startup


# ── API Endpoints ──────────────────────────────────────────────


@app.post("/api/log")
async def receive_log(request: Request):
    """Receive log entries from the extension."""
    import json
    from datetime import datetime
    body = await request.json()
    entries = body if isinstance(body, list) else [body]
    with open(_log_file, "a") as f:
        for entry in entries:
            ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            level = entry.get("level", "info").upper()
            msg = entry.get("message", "")
            data = entry.get("data")
            line = f"[{ts}] {level}: {msg}"
            if data:
                line += f" | {json.dumps(data)}"
            f.write(line + "\n")
    return {"status": "ok"}


@app.get("/api/log")
async def get_logs(tail: int = 100):
    """Return recent extension logs."""
    if not _log_file.exists():
        return {"logs": []}
    lines = _log_file.read_text().strip().splitlines()
    return {"logs": lines[-tail:]}


@app.get("/api/health")
async def health():
    gpu = "cpu"
    try:
        import torch
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            gpu = "mps"
    except ImportError:
        pass
    return {"status": "ok", "gpu": gpu}


@app.get("/api/health/basic")
async def health_basic():
    """Lightweight health check that doesn't import torch."""
    return {"status": "ok"}


@app.get("/api/stats", response_model=StatsResponse)
async def stats():
    return get_stats()


@app.post("/api/analyze/batch", response_model=AnalyzeBatchResponse)
async def analyze_batch(req: AnalyzeBatchRequest):
    start = time.time()

    # Register photos in DB
    upsert_photos([item.model_dump() for item in req.items])

    # Run analysis pipeline
    from .analysis.pipeline import run_pipeline

    results = await run_pipeline(req.items)

    elapsed = (time.time() - start) * 1000
    return AnalyzeBatchResponse(
        results=results,
        batch_size=len(req.items),
        processing_time_ms=round(elapsed, 1),
    )


@app.post("/api/analyze/batch/with-thumbnails")
async def analyze_batch_with_thumbnails(request: Request):
    """Receive thumbnails as multipart form data along with metadata."""
    form = await request.form()
    start = time.time()

    metadata_raw = form.get("metadata")
    if not metadata_raw:
        return JSONResponse({"error": "missing metadata field"}, status_code=400)

    import json
    items_data = json.loads(metadata_raw)
    items = [PhotoScore(**i) if "classification" in i else None for i in items_data]

    # Extract thumbnail files and cache to disk
    thumb_dir = settings.thumbnail_cache_dir
    thumb_dir.mkdir(parents=True, exist_ok=True)
    thumbnails: dict[str, bytes] = {}
    for key in form:
        if key.startswith("thumb_"):
            media_key = key[6:]  # strip "thumb_" prefix
            upload = form[key]
            data = await upload.read()
            thumbnails[media_key] = data
            (thumb_dir / f"{media_key}.jpg").write_bytes(data)

    from .models import PhotoMeta
    photo_metas = [PhotoMeta(**i) for i in items_data]
    upsert_photos([m.model_dump() for m in photo_metas])

    from .analysis.pipeline import run_pipeline_with_thumbnails
    results = await run_pipeline_with_thumbnails(photo_metas, thumbnails)

    elapsed = (time.time() - start) * 1000
    return AnalyzeBatchResponse(
        results=results,
        batch_size=len(photo_metas),
        processing_time_ms=round(elapsed, 1),
    )


@app.get("/api/thumb/{media_key}")
async def get_thumbnail(media_key: str):
    """Serve a cached thumbnail."""
    from fastapi.responses import FileResponse
    thumb_path = settings.thumbnail_cache_dir / f"{media_key}.jpg"
    if not thumb_path.exists():
        return JSONResponse({"error": "thumbnail not found"}, status_code=404)
    return FileResponse(thumb_path, media_type="image/jpeg")


@app.get("/api/photo/{media_key}")
async def photo_detail(media_key: str):
    photo = get_photo(media_key)
    if not photo:
        return JSONResponse({"error": "not found"}, status_code=404)
    return photo


@app.post("/api/photo/{media_key}/override")
async def override(media_key: str, req: OverrideRequest):
    if req.classification not in ("keep", "delete"):
        return JSONResponse({"error": "must be 'keep' or 'delete'"}, status_code=400)
    set_user_override(media_key, req.classification)
    return {"status": "ok", "media_key": media_key, "classification": req.classification}


@app.get("/api/duplicates")
async def duplicates():
    return {"groups": get_duplicate_groups()}


@app.get("/api/photos")
async def photos_list(
    classification: str | None = None,
    limit: int = 50,
    offset: int = 0,
    sort_by: str = "combined_score",
    sort_dir: str = "asc",
):
    return {
        "photos": get_photos(classification, limit, offset, sort_by, sort_dir),
        "limit": limit,
        "offset": offset,
    }


# ── Dashboard Routes ───────────────────────────────────────────


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse(
        request=request, name="dashboard.html",
        context={"stats": get_stats()},
    )


@app.get("/dashboard/partials/grid", response_class=HTMLResponse)
async def dashboard_grid(
    request: Request,
    classification: str | None = None,
    limit: int = 50,
    offset: int = 0,
    sort_by: str = "combined_score",
    sort_dir: str = "asc",
):
    photos = get_photos(classification, limit, offset, sort_by, sort_dir)
    return templates.TemplateResponse(
        request=request, name="partials/photo_grid.html",
        context={
            "photos": photos, "offset": offset, "limit": limit,
            "classification": classification, "sort_by": sort_by, "sort_dir": sort_dir,
        },
    )


@app.get("/dashboard/partials/stats", response_class=HTMLResponse)
async def dashboard_stats(request: Request):
    return templates.TemplateResponse(
        request=request, name="partials/stats.html",
        context={"stats": get_stats()},
    )


@app.get("/dashboard/photo/{media_key}", response_class=HTMLResponse)
async def dashboard_photo_detail(request: Request, media_key: str):
    photo = get_photo(media_key)
    return templates.TemplateResponse(
        request=request, name="partials/photo_detail.html",
        context={"photo": photo},
    )


@app.get("/dashboard/duplicates", response_class=HTMLResponse)
async def dashboard_duplicates(request: Request):
    return templates.TemplateResponse(
        request=request, name="duplicates.html",
        context={"groups": get_duplicate_groups(), "stats": get_stats()},
    )


# ── CLI ────────────────────────────────────────────────────────


@click.group()
def cli():
    """gpclean — AI-powered Google Photos cleanup"""
    pass


@cli.command()
@click.option("--host", default=settings.host)
@click.option("--port", default=settings.port, type=int)
def serve(host: str, port: int):
    """Start the backend server + dashboard."""
    from rich.console import Console

    console = Console()
    console.print(f"\n  [bold]THE LIGHTBOX[/bold]  [dim]gpclean v0.1.0[/dim]\n")
    console.print(f"  Dashboard:  [link]http://{host}:{port}/dashboard[/link]")
    console.print(f"  API:        [link]http://{host}:{port}/api/health[/link]\n")

    init_db()
    uvicorn.run(app, host=host, port=port, log_level="info")


@cli.command()
def stats():
    """Print library scan stats."""
    from rich.console import Console
    from rich.table import Table

    init_db()
    s = get_stats()
    console = Console()
    table = Table(title="Library Stats")
    table.add_column("Category", style="bold")
    table.add_column("Count", justify="right")
    table.add_row("Total", str(s["total"]))
    table.add_row("Classified", str(s["classified"]))
    table.add_row("[green]Keep[/green]", str(s["keep"]))
    table.add_row("[red]Delete[/red]", str(s["delete"]))
    table.add_row("[yellow]Maybe[/yellow]", str(s["maybe"]))
    table.add_row("[blue]Duplicate[/blue]", str(s["duplicate"]))
    console.print(table)


if __name__ == "__main__":
    cli()
