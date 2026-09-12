"""Backend module for iPod Wrapped - handles data processing and analysis"""

from .constants import *
from .log_parser import LogParser
from .helpers import (
    _find_rockbox_device,
    _find_playback_logs,
    _find_music_directory,
    _extract_song_path,
    _list_dir_song_paths,
    _fix_filenames_in_db
)
from .db import *
from .cache import _load_genre_cache, _save_genre_cache
from .album_art_fixer import process_images, organize_music_files, clear_temp_directory
from .creds_manager import save_credentials, get_credentials, has_credentials, delete_credentials

__all__ = [
    'LogParser',
    '_find_rockbox_device',
    '_find_playback_logs',
    'process_images',
    'organize_music_files',
    'clear_temp_directory',
    'save_credentials',
    'get_credentials',
    'has_credentials',
    'delete_credentials',
    '_extract_song_path',
    '_load_genre_cache',
    '_save_genre_cache',
    '_find_music_directory',
    '_list_dir_song_paths',
    '_fix_filenames_in_db'
]
