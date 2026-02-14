"""Cache + 'Last Processed' logic for iPod Wrapped"""

import json
import os
from typing import Dict

from .constants import STORAGE_DIR

def _load_genre_cache() -> Dict[str, str]:
    """Load and return genre cache from disk"""
    cache_path = os.path.join(STORAGE_DIR, 'genre_cache.json')
    if os.path.exists(cache_path):
        try:
            with open(cache_path, 'r', encoding='utf-8') as f:
                genre_data = json.load(f)
            print(f"Loaded {len(genre_data)} genres from cache")
            return genre_data
        except Exception as e:
            print(f"Failed to load genre cache: {e}")

    return {}

def _save_genre_cache(genre_data: dict) -> None:
    """Saves the given genre cache to disk"""
    cache_path = os.path.join(STORAGE_DIR, 'genre_cache.json')
    try:
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(genre_data, f)
        print(f"Saved {len(genre_data)} genres to cache")
    except Exception as e:
        print(f"Failed to save genre cache: {e}")