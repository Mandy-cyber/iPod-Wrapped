import json
import os

from .constants import STORAGE_DIR, VISUAL_PREFS_PATH


def load_visual_prefs() -> dict:
    """Loads visual mode preferences from disk.

    Returns:
        dict: {'colors': {category: hex_color}}, empty dict if no
        prefs file exists yet
    """
    if not os.path.exists(VISUAL_PREFS_PATH):
        return {}

    try:
        with open(VISUAL_PREFS_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Failed to load visual mode prefs: {e}")
        return {}


def save_visual_color(category: str, hex_color: str) -> bool:
    """Saves a category's chosen background color to disk, preserving
    any other saved preferences.

    Returns:
        bool: True if successful, False otherwise
    """
    prefs = load_visual_prefs()
    prefs.setdefault('colors', {})[category] = hex_color

    try:
        os.makedirs(STORAGE_DIR, exist_ok=True)
        with open(VISUAL_PREFS_PATH, 'w', encoding='utf-8') as f:
            json.dump(prefs, f, indent=2)
        return True
    except OSError as e:
        print(f"Failed to save visual mode prefs: {e}")
        return False
