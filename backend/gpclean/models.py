from pydantic import BaseModel


class PhotoMeta(BaseModel):
    media_key: str
    dedup_key: str | None = None
    thumb_url: str | None = None
    res_width: int | None = None
    res_height: int | None = None
    timestamp: int | None = None
    filename: str | None = None
    is_favorite: bool = False
    is_archived: bool = False


class AnalyzeBatchRequest(BaseModel):
    items: list[PhotoMeta]


class PhotoScore(BaseModel):
    media_key: str
    classification: str
    scores: dict
    reason: str | None = None


class AnalyzeBatchResponse(BaseModel):
    results: list[PhotoScore]
    batch_size: int
    processing_time_ms: float


class OverrideRequest(BaseModel):
    classification: str  # "keep" or "delete"


class StatsResponse(BaseModel):
    total: int
    classified: int
    keep: int
    delete: int
    maybe: int
    duplicate: int
