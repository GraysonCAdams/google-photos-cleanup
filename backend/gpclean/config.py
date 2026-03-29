from pathlib import Path
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Server
    host: str = "127.0.0.1"
    port: int = 8787
    data_dir: Path = Path.home() / ".gpclean"
    db_path: Path = Path.home() / ".gpclean" / "gpclean.db"
    thumbnail_cache_dir: Path = Path.home() / ".gpclean" / "thumbnails"

    # Tier 1 thresholds
    blur_threshold: float = 50.0
    dark_threshold: float = 30.0
    bright_threshold: float = 240.0
    min_resolution: int = 50000  # width * height

    # Tier 2 dedup
    dedup_max_distance: int = 10  # hamming distance

    # Tier 3 IQA
    topiq_delete_threshold: float = 0.3
    topiq_keep_threshold: float = 0.6
    nima_delete_threshold: float = 4.0
    nima_keep_threshold: float = 6.0

    # Tier 4 VLM
    vlm_enabled: bool = False
    vlm_model: str = "mlx-community/Qwen2.5-VL-3B-Instruct-4bit"

    model_config = {"env_prefix": "GPCLEAN_"}


settings = Settings()
