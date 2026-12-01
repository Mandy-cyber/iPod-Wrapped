"""General helpers for iPod Wrapped"""

import glob
import os
import pathlib
import re
import shutil
import psutil
import platform
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .album_art_fixer import (
    clear_temp_directory,
    organize_music_files,
    process_images
)

from .constants import (
    DB_TYPE, DEFAULT_ALBUM_ART_DIR, 
    SONG_EXTENSIONS, GENRE_MAPPINGS, BATCH_SIZE
)
from .db import (
    _update_song_metadata, _update_album_genres, _get_songs_from_db_batched,
    _get_songs_with_genres_batched, _batch_update_genres,
    _make_db_accessories, _query_song_metadata, _aggregate_play_stats,
    _load_combined_stats, set_album_art_last_processed,
    should_process_album_art, _get_metadata_timestamp, _set_metadata_timestamp
)

#--------------------------------------------
# LOG PARSER HELPERS
#--------------------------------------------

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

def _find_playback_logs() -> List[str]:
    """Finds all playback log files on a Rockbox device. Rockbox rotates
    the active playback.log into playback_0001.log, playback_0002.log,
    etc. once it grows too large, so there may be several files to
    combine rather than just one.

    Returns:
        List[str]: paths to all playback logs found, ordered oldest to
        newest (rotated logs sorted by their number, with the active
        playback.log - which has no number - always last).
    """
    # find rockbox device
    rockbox_device = _find_rockbox_device()
    if not rockbox_device:
        return []

    # look for `playback.log` and rotated `playback_XXXX.log` files
    full_pattern = os.path.join(f"{rockbox_device}/.rockbox", '**', "playback*.log")
    found_files = glob.glob(full_pattern, recursive=True)

    def sort_key(path: str):
        match = re.match(r'playback_(\d+)\.log$', os.path.basename(path))
        # active playback.log has no number, always newest
        return (0, int(match.group(1))) if match else (1, 0)

    return sorted(found_files, key=sort_key)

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

    # collect all songs
    all_songs = []
    for song_batch in _get_songs_with_genres_batched(db_type, db_accessories, batch_size):
        all_songs.extend(song_batch)

    # process songs
    batch_updates = []
    for song_data in all_songs:
        # setup
        song = song_data.get('song')
        artist = song_data.get('artist')
        album = song_data.get('album')
        genres = song_data.get('genres', '')

        if not genres or not all([song, artist, album]):
            continue

        # normalize + add to batch if changed
        new_genre_str = _normalize_genres(genres)
        if new_genre_str != genres:
            batch_updates.append((new_genre_str, song, artist, album))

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

def update_album_genres(album: str, artist: str, genres: str) -> bool:
    """Normalizes and saves the given genres for every song in an album.

    Args:
        album: album name
        artist: artist name
        genres: comma-separated genres string to save

    Returns:
        bool: True if the update succeeded, False otherwise
    """
    db_accessories = _make_db_accessories()
    if not db_accessories:
        return False

    try:
        normalized = _normalize_genres(genres)
        _update_album_genres(album, artist, normalized, db_accessories=db_accessories)
        return True
    except Exception as e:
        print(f"Failed to update genres for {album} by {artist}: {e}")
        return False
    finally:
        _, conn = db_accessories
        conn.close()

def should_show_missing_data_notice() -> bool:
    """Checks whether the 'albums missing data' notice should be shown.

    Returns:
        bool: True unless the user has dismissed it for good
    """
    db_accessories = _make_db_accessories()
    if not db_accessories:
        return True

    try:
        dismissed = _get_metadata_timestamp(
            'hide_missing_data_notice', db_accessories=db_accessories
        )
        return dismissed == 0
    finally:
        _, conn = db_accessories
        conn.close()

def dismiss_missing_data_notice() -> None:
    """Permanently dismisses the 'albums missing data' notice."""
    db_accessories = _make_db_accessories()
    if not db_accessories:
        return

    try:
        _set_metadata_timestamp(
            'hide_missing_data_notice', 1, db_accessories=db_accessories
        )
    finally:
        _, conn = db_accessories
        conn.close()

#--------------------------------------------
# APP HELPERS
#--------------------------------------------
def ms_to_mmss(milliseconds: int) -> str:
    """Convert milliseconds to mm:ss format

    Args:
        milliseconds (int): time in milliseconds

    Returns:
        str: time in mm:ss format
    """
    if not milliseconds:
        return "0:00"

    total_seconds = milliseconds // 1000
    minutes = total_seconds // 60
    seconds = total_seconds % 60

    return f"{minutes}:{seconds:02d}"

_album_art_dir_cache: Dict[str, Tuple[float, Dict[str, str]]] = {}

def _get_available_art(album_art_storage: pathlib.Path) -> Dict[str, str]:
    """Returns a cached {album_name: art_path} mapping for the given directory,
    rebuilt only when the directory's contents have changed since the last call.

    Args:
        album_art_storage (pathlib.Path): the directory to scan for cover art

    Returns:
        Dict[str, str]: mapping of album name (from filename) to art file path
    """
    key = str(album_art_storage)
    try:
        mtime = os.stat(album_art_storage).st_mtime
    except OSError:
        return {}

    cached = _album_art_dir_cache.get(key)
    if cached and cached[0] == mtime:
        return cached[1]

    available_art = {}
    for filename in os.listdir(album_art_storage):
        if filename.endswith('_cover.jpg'):
            album_from_file = filename.replace('_cover.jpg', '')
            available_art[album_from_file] = os.path.join(album_art_storage, filename)

    _album_art_dir_cache[key] = (mtime, available_art)
    return available_art

def find_album_art(
    album: str,
    album_art_storage: pathlib.Path = DEFAULT_ALBUM_ART_DIR
) -> str:
    """Finds the art associated with the given album. Logic from Claude.

    Args:
        album (str): the album to search for
        album_art_storage (str): the location of album covers. Defaults to
        DEFAULT_ALBUM_ART_DIR

    Returns:
        str: the location of the album's specific cover art, or
        the path to missing_album_cover.jpg if not found
    """
    available_art = _get_available_art(album_art_storage)

    # try exact match first
    if album in available_art:
        return available_art[album]

    # try fuzzy match for truncated filenames or slight variations
    for file_album, file_art_path in available_art.items():
        # check if one is a prefix of the other (handles truncation)
        if file_album.startswith(album) or album.startswith(file_album):
            return file_art_path

        # check if only difference is version info like (Explicit) vs (Expanded Edition)
        # strip common version suffixes and compare
        album_base = re.sub(r' \((Explicit|Expanded Edition|Deluxe|Deluxe Version)\)$', '', album)
        file_base = re.sub(r' \((Explicit|Expanded Edition|Deluxe|Deluxe Version)\)$', '', file_album)

        if album_base == file_base and album_base != album:
            return file_art_path

    # no art found, return missing cover placeholder
    return os.path.join(album_art_storage, "missing_album_cover.jpg")

def generate_and_store_album_art(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_storage: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    force: bool = False
) -> bool:
    """Generates a cover.jpg for each album, and copies them locally

    Args:
        db_type: the type of database being used
        album_art_storage: where to store the generated album art
        force: whether to force reprocessing even if not needed

    Returns:
        bool: True if successful, false otherwise
    """
    # check if processing is needed
    if not force and not should_process_album_art(db_type):
        print("Album art is up to date, skipping processing")
        return True

    # locate "Music" dir
    music_dir = _find_music_directory()
    if not music_dir:
        print("Could not find Music directory on iPod")
        return False

    print(f"Found music directory: {music_dir}")

    try:
        # organize albums
        print("Organizing music files by album...")
        organize_music_files(music_dir)

        # check if covers already exist
        existing_covers = 0
        needs_extraction = 0

        for root, dirs, files in os.walk(music_dir):
            if '.rockbox' in dirs:
                dirs.remove('.rockbox')

            cover_path = os.path.join(root, 'cover.jpg')
            if os.path.exists(cover_path) and os.path.getsize(cover_path) > 0:
                existing_covers += 1
            else:
                needs_extraction += 1

        # extract art only if needed
        if needs_extraction > 0:
            process_images(music_dir)
        else:
            print("All albums already have cover art, skipping extraction")

        clear_temp_directory()

        # copy art to local storage
        print(f"Copying album art to {album_art_storage}...")
        os.makedirs(album_art_storage, exist_ok=True)

        copied_count = 0
        for root, dirs, files in os.walk(music_dir):
            # skip .rockbox directory
            if '.rockbox' in dirs:
                dirs.remove('.rockbox')

            # look for cover.jpg files
            if 'cover.jpg' in files:
                cover_path = os.path.join(root, 'cover.jpg')

                # create destination
                album_folder = os.path.basename(root)
                dest_filename = f"{album_folder}_cover.jpg"
                dest_path = os.path.join(album_art_storage, dest_filename)

                # copy to local storage
                shutil.copy2(cover_path, dest_path)
                copied_count += 1

        print(f"Successfully copied {copied_count} album covers to {album_art_storage}")

        # update cache timestamp
        set_album_art_last_processed(db_type)
        return True
    except Exception as e:
        print(f"Error processing album art: {e}")
        return False

_TRACK_NUMBER_PATTERN = re.compile(r'-\s*(\d{1,3})\.\s')

def get_track_number(path: Optional[str]) -> Optional[int]:
    """Extracts a track number from a song's stored filename (e.g.
    'Artist - 04. Song Title.flac' -> 4). Returns None if the 
    filename doesn't encode one.

    Args:
        path: the song's stored file path

    Returns:
        Optional[int]: the track number, or None if not found
    """
    if not path:
        return None
    match = _TRACK_NUMBER_PATTERN.search(os.path.basename(path))
    return int(match.group(1)) if match else None

def get_all_album_metadata(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    filters: Optional[dict] = None
) -> List[dict]:
    """Gets all metadata about all albums stored in the db.

    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        filters: optional filters for the query. Supported keys:
            - 'album': filter by specific album name
            - 'artist': filter by specific artist name
            - 'genre': filter by specific genre
            - 'song': filter by specific song name

    Returns:
        list: [
            {
                'art_path': str,
                'album_name': str,
                'artist': str,
                'genres': str,
                'songs': [
                    {
                        'song': str,
                        'song_length_ms': int,
                        'total_elapsed_ms': int,
                        'total_plays': int,
                        'track_number': Optional[int]
                    },
                    ...
                ]
            },
            ...
        ]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    db_accessories = _make_db_accessories()
    if not db_accessories:
        return []
    _, conn = db_accessories

    # query data
    songs_metadata = _query_song_metadata(db_type, db_accessories, filters)
    play_stats = _aggregate_play_stats(db_type, db_accessories, start_date, end_date)
    conn.close()

    # group by album
    albums_dict = {}
    for (song, artist, album), metadata in songs_metadata.items():
        album_key = (metadata['album'], artist)

        if album_key not in albums_dict:
            albums_dict[album_key] = {
                'album_name': metadata['album'],
                'artist': artist,
                'genres': metadata['genres'],
                'songs': []
            }

        stats = play_stats.get((song, artist, album), {'total_plays': 0, 'total_elapsed_ms': 0})
        albums_dict[album_key]['songs'].append({
            'song': song,
            'song_length_ms': metadata['song_length_ms'],
            'total_elapsed_ms': stats['total_elapsed_ms'],
            'total_plays': stats['total_plays'],
            'track_number': get_track_number(metadata.get('path'))
        })

    # process album art
    generate_and_store_album_art(db_type, album_art_dir)

    # build results
    return [
        {
            'art_path': find_album_art(data['album_name'], album_art_dir),
            'album_name': data['album_name'],
            'artist': data['artist'],
            'genres': data['genres'],
            'songs': data['songs']
        }
        for data in albums_dict.values()
    ]

def map_genre_to_songs(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    filters: Optional[dict] = None
) -> List[dict]:
    """Creates a mapping of genre to songs.

    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        filters: optional filters for the query. Supported keys:
            - 'album': filter by specific album name
            - 'artist': filter by specific artist name
            - 'genre': filter by specific genre
            - 'song': filter by specific song name

    Returns:
        list: [
            {
                'genre': str,
                'total_elapsed_ms': int,
                'total_plays': int,
                'songs': [
                    {
                        'song': str,
                        'artist': str,
                        'art_path': str
                    },
                    ...
                ]
            },
            ...
        ]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    db_accessories = _make_db_accessories()
    if not db_accessories:
        return []
    _, conn = db_accessories

    # load data
    stats = _load_combined_stats(db_type, db_accessories, start_date, end_date, filters)
    conn.close()

    # group by genre
    genre_dict = {}
    for song_data in stats:
        genres_str = song_data.get('genres', '')
        if not genres_str:
            continue

        art_path = find_album_art(song_data['album'], album_art_dir)

        for genre in genres_str.split(','):
            genre = genre.strip().lower() if genre.strip() else 'unknown'

            if genre not in genre_dict:
                genre_dict[genre] = {
                    'genre': genre,
                    'total_elapsed_ms': 0,
                    'total_plays': 0,
                    'songs': []
                }

            genre_dict[genre]['total_elapsed_ms'] += song_data.get('total_elapsed_ms', 0)
            genre_dict[genre]['total_plays'] += song_data.get('total_plays', 0)
            genre_dict[genre]['songs'].append({
                'song': song_data['song'],
                'artist': song_data['artist'],
                'art_path': art_path
            })

    return list(genre_dict.values())

def get_all_songs_metadata(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    filters: Optional[dict] = None
) -> List[dict]:
    """Gets all songs and relevant metadata from the db.

    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        filters: optional filters for the query. Supported keys:
            - 'album': filter by specific album name
            - 'artist': filter by specific artist name
            - 'genre': filter by specific genre
            - 'song': filter by specific song name

    Returns:
        list: [
            {
                'title': str,
                'artist': str,
                'album': str,
                'duration': int,
                'metadata': {
                    'genres': str,
                    'art_path': str,
                    'total_elapsed_ms': int,
                    'total_plays': int,
                    'track_number': Optional[int]
                }
            },
            ...
        ]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    db_accessories = _make_db_accessories()
    if not db_accessories:
        return []
    _, conn = db_accessories

    # load data
    stats = _load_combined_stats(db_type, db_accessories, start_date, end_date, filters)
    conn.close()

    # build results
    return [
        {
            'title': s['song'],
            'artist': s['artist'],
            'album': s['album'],
            'duration': s['song_length_ms'],
            'metadata': {
                'genres': s['genres'],
                'art_path': find_album_art(s['album'], album_art_dir),
                'total_elapsed_ms': s['total_elapsed_ms'],
                'total_plays': s['total_plays'],
                'track_number': get_track_number(s.get('path'))
            }
        }
        for s in stats
    ]

def load_stats_from_db(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None
) -> List[dict]:
    """Loads song stats aggregated from plays table.
    
    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
  
    Returns:
        list: [
            {
                'song': str,
                'artist': str,
                'album': str,
                'genres': str,
                'total_plays': int,
                'song_length_ms': int,
                'total_elapsed_ms': int,
            },
            ...
        ]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    db_accessories = _make_db_accessories()
    if not db_accessories:
        return []
    _, conn = db_accessories

    # load data
    stats = _load_combined_stats(db_type, db_accessories, start_date, end_date)
    conn.close()

    return stats

def find_top_genres(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    n: int = 3,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    stats_data: Optional[List[dict]] = None
) -> List[dict]:
    """Finds the top n genres listened to based on total_elapsed_ms.

    For the curious cat: A song's elapsed time is split evenly across all
    of its tagged genres, so a multi-genre song doesn't inflate every one 
    of its genres and genre totals can't exceed real total listening time.

    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        n: the number of top genres to show. Defaults to 3
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        stats_data: pre-loaded stats data. If not provided,
            will load from database

    Returns:
        list: [{genre, total_elapsed_mins, album_art}]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    # setup
    stats = stats_data if stats_data is not None else load_stats_from_db(
        db_type, album_art_dir, start_date, end_date
    )
    if not stats:
        return []

    # aggregate by genre, splitting each song's elapsed time evenly across
    # its tags; key on lowercased genre name for consistent grouping
    # (matches map_genre_to_songs), but keep the first-seen casing to display
    genre_stats = {}
    for song in stats:
        genres_str = song.get('genres', '')
        if not genres_str:
            continue

        genre_names = [g.strip() if g.strip() else 'unknown' for g in genres_str.split(',')]
        elapsed_per_genre = song.get('total_elapsed_ms', 0) / len(genre_names)

        for genre in genre_names:
            key = genre.lower()
            if key not in genre_stats:
                genre_stats[key] = {
                    'display': genre,
                    'total_elapsed_ms': 0.0,
                    'album_art': find_album_art(song.get('album', ''), album_art_dir),
                    'top_contribution_ms': -1.0
                }
            genre_stats[key]['total_elapsed_ms'] += elapsed_per_genre

            # represent this genre with the art of whichever song
            # contributes the most listening time to it
            if elapsed_per_genre > genre_stats[key]['top_contribution_ms']:
                genre_stats[key]['top_contribution_ms'] = elapsed_per_genre
                genre_stats[key]['album_art'] = find_album_art(song.get('album', ''), album_art_dir)

    # drop genres with no actual listening time, sort by time desc with a
    # deterministic alphabetical tiebreaker, then get top n
    active_genres = [(k, d) for k, d in genre_stats.items() if d['total_elapsed_ms'] > 0]
    sorted_genres = sorted(
        active_genres, key=lambda x: (-x[1]['total_elapsed_ms'], x[1]['display'].lower())
    )[:n]

    return [
        {
            'genre': data['display'],
            'total_elapsed_mins': int(data['total_elapsed_ms'] // 60000),
            'album_art': data['album_art']
        }
        for _, data in sorted_genres
    ]

def find_top_artists(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    n: int = 3,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    stats_data: Optional[List[dict]] = None
) -> List[dict]:
    """Finds the top n artists listened to based on total_elapsed_ms.

    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        n: the number of top artists to show. Defaults to 3
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        stats_data: pre-loaded stats data. If not provided,
            will load from database

    Returns:
        list: [{artist, total_elapsed_mins, album_art}]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    # setup
    stats = stats_data if stats_data is not None else load_stats_from_db(
        db_type, album_art_dir, start_date, end_date
    )
    if not stats:
        return []

    # aggregate by artist
    artist_stats = {}
    for song in stats:
        artist = song.get('artist', '')
        if not artist:
            continue

        elapsed = song.get('total_elapsed_ms', 0)
        if artist not in artist_stats:
            artist_stats[artist] = {
                'total_elapsed_ms': 0,
                'album_art': find_album_art(song.get('album', ''), album_art_dir)
            }
        artist_stats[artist]['total_elapsed_ms'] += elapsed

    # drop artists with no actual listening time, sort by time desc with a
    # deterministic alphabetical tiebreaker, then get top n
    active_artists = [(a, d) for a, d in artist_stats.items() if d['total_elapsed_ms'] > 0]
    sorted_artists = sorted(
        active_artists, key=lambda x: (-x[1]['total_elapsed_ms'], x[0].lower())
    )[:n]

    return [
        {
            'artist': artist,
            'total_elapsed_mins': data['total_elapsed_ms'] // 60000,
            'album_art': data['album_art']
        }
        for artist, data in sorted_artists
    ]

def find_top_albums(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    n: int = 3,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    stats_data: Optional[List[dict]] = None
) -> List[dict]:
    """Finds the top n albums listened to based on total_elapsed_ms.

    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        n: the number of top albums to show. Defaults to 3
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        stats_data: pre-loaded stats data. If not provided,
            will load from database

    Returns:
        list: [{album, artist, total_elapsed_mins, album_art}]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    # setup
    stats = stats_data if stats_data is not None else load_stats_from_db(
        db_type, album_art_dir, start_date, end_date
    )
    if not stats:
        return []

    # aggregate by album + artist
    album_stats = {}
    for song in stats:
        album = song.get('album', '')
        artist = song.get('artist', '')
        if not album or not artist:
            continue

        elapsed = song.get('total_elapsed_ms', 0)
        album_key = (album, artist)
        if album_key not in album_stats:
            album_stats[album_key] = {
                'total_elapsed_ms': 0,
                'album_art': find_album_art(album, album_art_dir)
            }
        album_stats[album_key]['total_elapsed_ms'] += elapsed

    # drop albums with no actual listening time, sort by time desc with a
    # deterministic alphabetical tiebreaker, then get top n
    active_albums = [(k, d) for k, d in album_stats.items() if d['total_elapsed_ms'] > 0]
    sorted_albums = sorted(
        active_albums, key=lambda x: (-x[1]['total_elapsed_ms'], x[0][0].lower())
    )[:n]

    return [
        {
            'album': album,
            'artist': artist,
            'total_elapsed_mins': data['total_elapsed_ms'] // 60000,
            'album_art': data['album_art']
        }
        for (album, artist), data in sorted_albums
    ]

def find_top_songs(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    album_art_dir: pathlib.Path = DEFAULT_ALBUM_ART_DIR,
    n: int = 3,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    stats_data: Optional[List[dict]] = None
) -> List[dict]:
    """Finds the top n songs listened to based on total_plays.

    Args:
        db_type: the type of database being used
        album_art_dir: the directory where album art is stored
        n: the number of top songs to show. Defaults to 3
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        stats_data: pre-loaded stats data. If not provided,
            will load from database

    Returns:
        list: [{song, artist, total_plays, album_art}]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    # setup
    stats = stats_data if stats_data is not None else load_stats_from_db(
        db_type, album_art_dir, start_date, end_date
    )
    if not stats:
        return []

    # drop songs with no valid plays, sort by play count desc with a
    # deterministic alphabetical tiebreaker, then get top n
    active_songs = [s for s in stats if s.get('total_plays', 0) > 0]
    sorted_songs = sorted(
        active_songs, key=lambda x: (-x.get('total_plays', 0), x.get('song', '').lower())
    )[:n]

    return [
        {
            'song': s['song'],
            'artist': s['artist'],
            'total_plays': s['total_plays'],
            'album_art': find_album_art(s.get('album', ''), album_art_dir)
        }
        for s in sorted_songs
    ]

def get_total_listening_time(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    stats_data: Optional[List[dict]] = None
) -> int:
    """Calculates total listening time in minutes.

    Args:
        db_type: the type of database being used
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        stats_data: pre-loaded stats data. If not provided,
            will load from database

    Returns:
        int: total listening time in minutes
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    # setup
    stats = stats_data if stats_data is not None else load_stats_from_db(
        db_type, start_date=start_date, end_date=end_date
    )
    if not stats:
        return 0

    # sum all elapsed time
    total_ms = sum(s.get('total_elapsed_ms', 0) for s in stats)

    return total_ms // 60000

