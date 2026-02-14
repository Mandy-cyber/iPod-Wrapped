"""General helpers for iPod Wrapped"""

import glob
import os
import re
import psutil
import platform
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .constants import DB_TYPE, SONG_EXTENSIONS, GENRE_MAPPINGS, BATCH_SIZE
from .db import (
    _update_song_metadata, _get_songs_from_db_batched,
    _get_songs_with_genres_batched, _batch_update_genres
)

def _find_rockbox_device() -> Optional[str]:
    """Finds the mounted device with a .rockbox folder in it.
    Works for Windows and Linux (tested).
    
    Returns:
        Optional[str]: the location of the device, or None if failed
    """
    for partition in psutil.disk_partitions(all=False):
        # skip sys partitions on Windows
        if partition.device.startswith('C:\\') and platform.system() == "Windows":
            continue

        # found mount point
        mount_point = partition.mountpoint
        rockbox_path = Path(mount_point) / '.rockbox'
        
        try:
            # check if rockbox folder present
            if rockbox_path.exists() and rockbox_path.is_dir():
                print(f"Found Rockbox device at: {mount_point}")
                return mount_point
        except (PermissionError, OSError):
            # mount can't be accessed
            continue
    
    print("No Rockbox device found")
    return None

def _find_playback_log() -> Optional[str]:
    """Findsthe location of the playback.log file on a
    Rockbox device.
    
    Returns:
        Optional[str]: the location of the log file, or None if failed
    """
    # find rockbox device
    rockbox_device = _find_rockbox_device()
    if not rockbox_device:
        return None
    
    # look for `playback.log`
    full_pattern = os.path.join(f"{rockbox_device}/.rockbox", '**', "playback.log")
    found_files = glob.glob(full_pattern, recursive=True)
    if not found_files or len(found_files) == 0:
        return None
    return found_files[0]

def _find_music_directory() -> Optional[str]:
    """Finds the location of the 'Music' directory"""
    # find rockbox device
    rockbox_device = _find_rockbox_device()
    if not rockbox_device:
        return None
    
    # look for 'Music' dir
    for root, dirs, _ in os.walk(rockbox_device):
        for dir_name in dirs:
            if dir_name.lower() == 'music':
                return os.path.join(root, dir_name)
    
    return None
    
def _extract_song_path(full_path: str) -> str:
    """Extracts the path starting from /Music directory

    Args:
        full_path (str): the full file path from the log

    Returns:
        str: path starting from /Music/, empty string otherwise.
    """
    lower = full_path.lower()
    if "/music/" in lower:
        idx = lower.index("/music/")
        music_dir = full_path[idx:idx + len("/music/")]
        return music_dir + full_path[idx + len("/music/"):]
    return ""
    
def _list_dir_song_paths(music_dir: str) -> List[str]:
    """Returns a list of song paths starting from the given music directory"""
    song_paths = []
    for root, _, files in os.walk(music_dir):
        for file in files:
            for ext in SONG_EXTENSIONS:
                if file.endswith(ext):
                    song_paths.append(os.path.join(root, file))
                    break
                
    return song_paths

def _build_truncated_mappings(music_dir: str) -> Tuple[Dict, Dict]:
    """Scan music directory and build mappings of truncated to full names
    
    Args:
        music_dir: the path to the Music directory
        
    Returns:
        Tuple: (actual_albums, actual_songs) dicts
        - actual_albums: {artist: {truncated_album: full_album}}
        - actual_songs: {(artist, album): {truncated_song: full_song}}
    """
    # setup
    actual_albums = {}  # {artist: {truncated_album: full_album}}
    actual_songs = {}   # {(artist, album): {truncated_song: full_song}}
    
    for artist_dir in os.listdir(music_dir):
        # check if valid path
        artist_path = os.path.join(music_dir, artist_dir)
        if not os.path.isdir(artist_path) or artist_dir == '.rockbox':
            continue
        
        actual_albums[artist_dir] = {}
        
        for album_dir in os.listdir(artist_path):
            album_path = os.path.join(artist_path, album_dir)
            if not os.path.isdir(album_path):
                continue
            
            # store album name mappings (truncated at 40 chars)
            actual_albums[artist_dir][album_dir] = album_dir
            if len(album_dir) > 40:
                actual_albums[artist_dir][album_dir[:40]] = album_dir
            
            # scan songs in this album
            song_key = (artist_dir, album_dir)
            actual_songs[song_key] = {}
            
            for song_file in os.listdir(album_path):
                song_path = os.path.join(album_path, song_file)
                if not os.path.isfile(song_path):
                    continue
                
                # extract song stuff
                song_name = song_file
                for ext in SONG_EXTENSIONS:
                    if song_name.lower().endswith(ext):
                        song_name = song_name[:-len(ext)]
                        break
                
                # remove track number (e.g., "01. ", "1 ", "1-01. ")
                parts = song_name.split('.', 1)
                if len(parts) == 2:
                    prefix = parts[0].strip()
                    if prefix.isdigit() or re.match(r'^\d+-\d+$', prefix):
                        song_name = parts[1].strip()
                
                # store song name mappings (truncated at 40 chars)
                actual_songs[song_key][song_name] = song_name
                if len(song_name) > 40:
                    actual_songs[song_key][song_name[:40]] = song_name
    
    return actual_albums, actual_songs

def _fix_filenames_in_db(
    music_dir: str,
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple] = None
) -> bool:
    """Fixes truncated album and song names in the database
    to match actual filesystem names
    
    Args:
        music_dir: the path to the Music directory
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        
    Returns:
        bool: True if successful, False otherwise
    """
    # check for music dir
    if not music_dir or not os.path.exists(music_dir):
        print("Music directory not found")
        return False
    
    # build mappings with actual names
    print("Scanning music directory for actual filenames...")
    actual_albums, actual_songs = _build_truncated_mappings(music_dir)
    
    album_updates = 0
    song_updates = 0
    batch_size = 100
    
    # process songs in batches using generator
    for song_batch in _get_songs_from_db_batched(db_type, db_accessories, batch_size):
        for song_data in song_batch:
            song = song_data.get('song')
            album = song_data.get('album')
            artist = song_data.get('artist')
            
            if not all([song, album, artist]):
                continue
            
            update_fields = {}
            
            # check if album needs fixing
            if artist in actual_albums and album in actual_albums[artist]:
                full_album = actual_albums[artist][album]
                if full_album != album:
                    update_fields['album'] = full_album
            
            # check if song needs fixing
            album_to_check = update_fields.get('album', album)
            song_key = (artist, album_to_check)
            if song_key in actual_songs and song in actual_songs[song_key]:
                full_song = actual_songs[song_key][song]
                if full_song != song:
                    update_fields['song'] = full_song
            
            # update if needed
            if update_fields:
                _update_song_metadata(
                    str(song),
                    str(artist),
                    str(album),
                    update_fields,
                    db_type,
                    db_accessories
                )
                if 'album' in update_fields:
                    album_updates += 1
                if 'song' in update_fields:
                    song_updates += 1
    
    # housekeeping
    if album_updates or song_updates:
        print(f"Fixed {album_updates} album names and {song_updates} song names in database")
    else:
        print("No truncated names found in database")
    
    return True

def _normalize_genres(genre_string: str) -> str:
    """Normalize and deduplicate genres in the given string
    
    Args:
        genre_string: the string of genres to normalize
        
    Returns:
        str: the normalized + deduplicated genre string
    """
    # check
    if not genre_string:
        return ''
    
    # normalize
    genre_list = [g.strip() for g in genre_string.split(',')]
    normalized_genres = [GENRE_MAPPINGS.get(g.lower(), g) for g in genre_list]
    
    # remove duplicates
    seen = set()
    unique_genres = []
    for g in normalized_genres:
        if g.lower() not in seen:
            seen.add(g.lower())
            unique_genres.append(g)
    
    return ','.join(unique_genres)

def _merge_duplicate_genres(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple] = None
) -> bool:
    """Merges duplicate genres (e.g. hip-hop vs hip hop) in the database.
    
    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        
    Returns:
        bool: True if successful, False otherwise
    """
    updates_count = 0
    batch_size = BATCH_SIZE * 2
    
    # process songs in batches
    for song_batch in _get_songs_with_genres_batched(db_type, db_accessories, batch_size):
        batch_updates = []
        
        for song_data in song_batch:
            # setup
            song = song_data.get('song')
            artist = song_data.get('artist')
            genres = song_data.get('genres', '')
            
            if not genres or not all([song, artist]):
                continue
            
            # normalize + add to batch if changed
            new_genre_str = _normalize_genres(genres)
            if new_genre_str != genres:
                batch_updates.append((new_genre_str, song, artist))
        
        # batch update
        if batch_updates:
            _batch_update_genres(batch_updates, db_type, db_accessories)
            updates_count += len(batch_updates)
    
    # housekeeping
    if updates_count:
        print(f"Genre normalization of {updates_count} songs occurred")
    else:
        print("No genre duplicates found")
    
    return True






