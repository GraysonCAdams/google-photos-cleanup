"""Tier 2: Perceptual hash deduplication."""

import io
import uuid

import imagehash
from PIL import Image

from ..config import settings
from ..db import get_db
from ..models import PhotoMeta


def compute_phash(image_data: bytes) -> str | None:
    """Compute perceptual hash for an image."""
    try:
        img = Image.open(io.BytesIO(image_data))
        h = imagehash.phash(img)
        return str(h)
    except Exception:
        return None


def find_duplicates_in_batch(
    items: list[PhotoMeta],
    thumbnails: dict[str, bytes],
) -> dict[str, dict]:
    """Find duplicates within a batch and against existing DB entries.

    Returns dict mapping media_key -> {phash, duplicate_group_id, is_best_in_group, classification}.
    """
    results: dict[str, dict] = {}

    # Compute hashes for new items
    new_hashes: dict[str, str] = {}
    for item in items:
        thumb = thumbnails.get(item.media_key)
        if not thumb:
            continue
        h = compute_phash(thumb)
        if h:
            new_hashes[item.media_key] = h
            results[item.media_key] = {"phash": h}

    if not new_hashes:
        return results

    # Load existing hashes from DB
    with get_db() as conn:
        rows = conn.execute(
            "SELECT media_key, phash, res_width, res_height, is_favorite FROM photos WHERE phash IS NOT NULL"
        ).fetchall()
        existing_hashes = {row["media_key"]: row for row in rows}

    # Build resolution lookup for new items
    item_lookup = {item.media_key: item for item in items}

    # Find matches: compare each new hash against all known hashes
    for media_key, hash_str in new_hashes.items():
        new_hash = imagehash.hex_to_hash(hash_str)

        for existing_key, existing_row in existing_hashes.items():
            if existing_key == media_key:
                continue
            existing_hash = imagehash.hex_to_hash(existing_row["phash"])
            distance = new_hash - existing_hash
            if distance <= settings.dedup_max_distance:
                # Found a duplicate pair
                group_id = existing_row.get("duplicate_group_id") if isinstance(existing_row, dict) else None

                # Check if existing item already has a group
                with get_db() as conn:
                    row = conn.execute(
                        "SELECT duplicate_group_id FROM photos WHERE media_key = ?",
                        (existing_key,),
                    ).fetchone()
                    group_id = row["duplicate_group_id"] if row and row["duplicate_group_id"] else None

                if not group_id:
                    group_id = str(uuid.uuid4())[:8]
                    # Assign group to existing item
                    with get_db() as conn:
                        conn.execute(
                            "UPDATE photos SET duplicate_group_id = ? WHERE media_key = ?",
                            (group_id, existing_key),
                        )

                # Determine best in group
                new_item = item_lookup.get(media_key)
                new_res = (new_item.res_width or 0) * (new_item.res_height or 0) if new_item else 0
                existing_res = (existing_row["res_width"] or 0) * (existing_row["res_height"] or 0)
                existing_fav = existing_row["is_favorite"]

                # Favorites always win
                if existing_fav:
                    is_best = False
                elif new_item and new_item.is_favorite:
                    is_best = True
                else:
                    is_best = new_res > existing_res

                results[media_key] = {
                    "phash": hash_str,
                    "duplicate_group_id": group_id,
                    "is_best_in_group": is_best,
                    "classification": "duplicate" if not is_best else None,
                }
                break  # One match is enough

    # Also add to existing hashes for intra-batch comparison
    for media_key, hash_str in new_hashes.items():
        existing_hashes[media_key] = {
            "media_key": media_key,
            "phash": hash_str,
            "res_width": item_lookup.get(media_key, PhotoMeta(media_key=media_key)).res_width,
            "res_height": item_lookup.get(media_key, PhotoMeta(media_key=media_key)).res_height,
            "is_favorite": item_lookup.get(media_key, PhotoMeta(media_key=media_key)).is_favorite,
        }

    return results
