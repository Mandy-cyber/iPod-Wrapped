"""Helpers for interactions with database"""
import os
import pathlib
import re
import sqlite3
from time import time
from typing import List, Dict, Optional, Tuple, Any
from .constants import (
    DB_TYPE,
    BATCH_SIZE,
    DEFAULT_DB_PATH,
    DEFAULT_ALBUM_ART_DIR,
    VALID_PLAY_MIN_SECONDS,
    VALID_PLAY_RATIO,
    VALID_PLAY_MAX_SECONDS,
)
from .schema import (
    SQLITE_SONGS_TABLE, SQLITE_PLAYS_TABLE, SQLITE_METADATA_TABLE,
    SQLITE_PLAYS_TIMESTAMP_INDEX, SQLITE_PLAYS_SONG_ARTIST_INDEX,
    TABLE_COLUMNS,
)

#--------------------------------------------
# LOG PARSER
#--------------------------------------------
def _init_db(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Creates all schema tables and indices if they don't exist.

    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    cursor, conn = db_accessories

    # create tables
    cursor.execute(SQLITE_SONGS_TABLE)
    cursor.execute(SQLITE_PLAYS_TABLE)
    cursor.execute(SQLITE_METADATA_TABLE)

    # migrate *before* indices
    _migrate_schema(cursor, conn)

    # create indices
    cursor.execute(SQLITE_PLAYS_TIMESTAMP_INDEX)
    cursor.execute(SQLITE_PLAYS_SONG_ARTIST_INDEX)

    conn.commit()

def _migrate_schema(cursor, conn) -> None:
    """Adds any columns a pre-existing db is missing compared to
    the current schema."""
    for table, columns in TABLE_COLUMNS.items():
        existing = {row[1] for row in cursor.execute(f'PRAGMA table_info({table})').fetchall()}
        for name, col_type in columns:
            if name not in existing:
                cursor.execute(f'ALTER TABLE {table} ADD COLUMN {name} {col_type}')
    conn.commit()

def _batch_add_to_db(
    songs_batch: List[dict],
    plays_batch: List[dict],
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Adds batches of songs and plays to the database.
    
    Args:
        songs_batch: list of song entries to add
        plays_batch: list of play entries to add
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL,
                       or other connection objects for different DB_TYPEs.
    """
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError
    
    if db_accessories is None:
        raise ValueError("db_accessories (cursor, conn) required for LOCAL database")
    
    cursor, conn = db_accessories
    
    # find unique song:artist:album keys
    unique_songs = {}
    for song in songs_batch:
        key = f"{song['song']}:{song['artist']}:{song['album']}"
        if key not in unique_songs:
            unique_songs[key] = song
    
    try:
        # batch insert songs
        if unique_songs:
            song_values = [
                (
                    s['song'],
                    s['album'],
                    s['artist'],
                    s['genres'],
                    s['song_length_ms'],
                    s['path']
                )
                for s in unique_songs.values()
            ]
            cursor.executemany(
                """INSERT OR IGNORE INTO songs 
                (song, album, artist, genres, song_length_ms, path) 
                VALUES (?, ?, ?, ?, ?, ?)""",
                song_values
            )
    except Exception as e:
        print(f"Failed to batch insert songs: {e}")
    
    # batch insert plays
    try:
        if plays_batch:
            play_values = [
                (
                    p['timestamp'],
                    p['elapsed_ms'],
                    p['length_ms'],
                    p['file_path'],
                    p['album'],
                    p['genres'],
                    p['artist'],
                    p['song']
                )
                for p in plays_batch
            ]
            cursor.executemany(
                """INSERT OR IGNORE INTO plays 
                (timestamp, elapsed_ms, length_ms, file_path, album, genres, artist, song) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                play_values
            )
    except Exception as e:
        print(f"Failed to batch insert plays: {e}")
    
    # commit
    conn.commit()
    
def _get_metadata_timestamp(
    key: str,
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None,
) -> int:
    """Gets a timestamp value from the processing_metadata table.

    Args:
        key: the metadata key to look up (e.g. 'last_processed', 'album_art_last_processed')
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL

    Returns:
        int: the timestamp, or 0 if none found
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # execute
    cursor, _ = db_accessories
    try:
        cursor.execute(
            "SELECT value FROM processing_metadata WHERE key = ?",
            (key,)
        )
        result = cursor.fetchone()
        return int(result[0]) if result else 0
    except sqlite3.OperationalError:
        return 0

def _set_metadata_timestamp(
    key: str,
    timestamp: int,
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Sets a timestamp value in the processing_metadata table.

    Args:
        key: the metadata key to store (e.g. 'last_processed', 'album_art_last_processed')
        timestamp: the timestamp to save
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # execute
    cursor, conn = db_accessories
    cursor.execute(
        """INSERT OR REPLACE INTO processing_metadata (key, value)
           VALUES (?, ?)""",
        (key, str(timestamp))
    )
    conn.commit()
    
def _get_songs_from_db_batched(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None,
    batch_size: int = BATCH_SIZE * 2
):
    """Generator that yields batches of songs from the database.
    
    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        batch_size: the number of songs to fetch per batch
        
    Yields:
        List: song dictionaries with keys: song, artist, album
    """
    # check
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError
    
    if db_accessories is None:
        raise ValueError
    
    # setup + execute
    cursor, _ = db_accessories
    cursor.execute('SELECT song, artist, album FROM songs WHERE song IS NOT NULL AND artist IS NOT NULL')
    
    while True:
        rows = cursor.fetchmany(batch_size)
        if not rows:
            break
        
        yield [
            {'song': row[0], 'artist': row[1], 'album': row[2]}
            for row in rows
        ]
        
def _update_song_metadata(
    song: str,
    artist: str,
    album: str,
    update_fields: Dict[str, str],
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Update song metadata in the database.
    
    Args:
        song: original song name
        artist: artist name
        album: original album name
        update_fields: fields to update (e.g., {'song': 'new_name', 'album': 'new_album'})
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
    """
    # checks
    if not update_fields:
        return
    
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError
    
    if db_accessories is None:
        raise ValueError
    
    # setup
    cursor, conn = db_accessories
    set_clause = ', '.join([f"{k} = ?" for k in update_fields.keys()])
    params = list(update_fields.values())
    params.extend([song, artist, album])
    
    # execute
    cursor.execute(
        f'UPDATE songs SET {set_clause} WHERE song = ? AND artist = ? AND album = ?',
        params
    )
    conn.commit()

def _update_album_genres(
    album: str,
    artist: str,
    genres: str,
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Update the genres for every song in the given album.

    Args:
        album: album name
        artist: artist name
        genres: the new genres string to set
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # execute
    cursor, conn = db_accessories
    cursor.execute(
        'UPDATE songs SET genres = ? WHERE album = ? AND artist = ?',
        (genres, album, artist)
    )
    conn.commit()

def _get_songs_with_genres_batched(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None,
    batch_size: int = BATCH_SIZE * 2
):
    """Generator that yields batches of songs with genres from the database
    
    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        batch_size: the number of songs to fetch per batch
        
    Yields:
        List: song dicts with keys: song, artist, album, genres
    """
    # check
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # setup
    cursor, _ = db_accessories
    cursor.execute(
        "SELECT song, artist, album, genres FROM songs WHERE genres IS NOT NULL AND genres != ''"
    )

    # execute
    while True:
        rows = cursor.fetchmany(batch_size)
        if not rows:
            break

        yield [
            {'song': row[0], 'artist': row[1], 'album': row[2], 'genres': row[3]}
            for row in rows
        ]

def _get_existing_song_keys(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> set:
    """Returns a set of 'song:artist:album' keys for all songs in the database.

    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL

    Returns:
        set: all existing song:artist:album keys
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # execute
    cursor, _ = db_accessories
    cursor.execute('SELECT song, artist, album FROM songs')
    return {f"{row[0]}:{row[1]}:{row[2]}" for row in cursor.fetchall()}

def _batch_update_genres(
    updates: List[Tuple[str, str, str, str]],
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Batch update genres for multiple songs

    Args:
        updates: the list of (new_genres, song, artist, album) tuples
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
    """
    # checks
    if not updates:
        return

    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError(f"Database type {db_type} not yet supported")

    if db_accessories is None:
        raise ValueError("db_accessories (cursor, conn) required for LOCAL database")

    # setup + execute
    cursor, conn = db_accessories
    cursor.executemany(
        'UPDATE songs SET genres = ? WHERE song = ? AND artist = ? AND album = ?',
        updates
    )
    conn.commit()


#--------------------------------------------
# APP
#--------------------------------------------
def _query_song_metadata(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None,
    filters: Optional[Dict] = None
) -> Dict[Tuple[str, str, str], dict]:
    """Query songs table with optional filters.

    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        filters: optional filters dict. Supported keys:
            - 'album': exact album name
            - 'artist': exact artist name
            - 'song': exact song name
            - 'genre': partial match (case-insensitive)

    Returns:
        dict: {(song, artist, album): {album, artist, genres, song_length_ms, path}}
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # build query
    cursor, _ = db_accessories
    conditions = ['album IS NOT NULL', 'artist IS NOT NULL']
    params = []

    if filters:
        if filters.get('album'):
            conditions.append('album = ?')
            params.append(filters['album'])
        if filters.get('artist'):
            conditions.append('artist = ?')
            params.append(filters['artist'])
        if filters.get('song'):
            conditions.append('song = ?')
            params.append(filters['song'])

    # execute
    where_clause = ' AND '.join(conditions)
    cursor.execute(f'''
        SELECT song, artist, album, genres, song_length_ms, path
        FROM songs
        WHERE {where_clause}
    ''', params)

    # apply genre filter in python (partial match)
    genre_filter = (filters or {}).get('genre', '').lower()

    result = {}
    for row in cursor.fetchall():
        if genre_filter:
            genres = (row[3] or '').lower()
            if genre_filter not in genres:
                continue

        result[(row[0], row[1], row[2])] = {
            'album': row[2],
            'artist': row[1],
            'genres': row[3] or '',
            'song_length_ms': row[4] or 0,
            'path': row[5]
        }

    return result

def _aggregate_play_stats(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None
) -> Dict[Tuple[str, str, str], dict]:
    """Aggregate play statistics from the plays table.

    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp

    Returns:
        dict: {(song, artist, album): {total_plays, total_elapsed_ms}}
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # build query
    cursor, _ = db_accessories
    min_ms = VALID_PLAY_MIN_SECONDS * 1000
    max_ms = VALID_PLAY_MAX_SECONDS * 1000
    conditions = [f'''(
        (length_ms IS NOT NULL AND length_ms > {min_ms} AND elapsed_ms >= MIN(length_ms * {VALID_PLAY_RATIO}, {max_ms}))
        OR ((length_ms IS NULL OR length_ms <= {min_ms}) AND elapsed_ms >= {min_ms})
    )''']
    params = []

    if start_date is not None:
        conditions.append('timestamp >= ?')
        params.append(start_date)
    if end_date is not None:
        conditions.append('timestamp <= ?')
        params.append(end_date)

    where_clause = 'WHERE ' + ' AND '.join(conditions)

    # execute
    cursor.execute(f'''
        SELECT
            song,
            artist,
            album,
            COUNT(*) as total_plays,
            COALESCE(SUM(elapsed_ms), 0) as total_elapsed_ms
        FROM plays
        {where_clause}
        GROUP BY song, artist, album
    ''', params)

    return {
        (row[0], row[1], row[2]): {
            'total_plays': row[3],
            'total_elapsed_ms': row[4]
        }
        for row in cursor.fetchall()
    }

def _load_combined_stats(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_accessories: Optional[Tuple[Any, ...]] = None,
    start_date: Optional[int] = None,
    end_date: Optional[int] = None,
    filters: Optional[Dict] = None
) -> List[dict]:
    """Load song metadata combined with aggregated play statistics.

    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        start_date: filter plays from this unix timestamp onwards
        end_date: filter plays up to this unix timestamp
        filters: optional filters for songs query

    Returns:
        list: [{song, artist, album, genres, song_length_ms, path, total_plays, total_elapsed_ms}, ...]
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # query
    songs = _query_song_metadata(db_type, db_accessories, filters)
    play_stats = _aggregate_play_stats(db_type, db_accessories, start_date, end_date)

    # combine
    return [
        {
            'song': song,
            'artist': artist,
            'album': meta['album'],
            'genres': meta['genres'],
            'song_length_ms': meta['song_length_ms'],
            'path': meta['path'],
            **play_stats.get((song, artist, album), {'total_plays': 0, 'total_elapsed_ms': 0})
        }
        for (song, artist, album), meta in songs.items()
    ]

def _make_db_accessories(db_path: pathlib.Path = DEFAULT_DB_PATH) -> tuple:
    """Creates a sqlite3 cursor and conn, ensuring the schema exists and
    is migrated to the latest columns first"""
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute(SQLITE_SONGS_TABLE)
        cursor.execute(SQLITE_PLAYS_TABLE)
        cursor.execute(SQLITE_METADATA_TABLE)
        _migrate_schema(cursor, conn)
        cursor.execute(SQLITE_PLAYS_TIMESTAMP_INDEX)
        cursor.execute(SQLITE_PLAYS_SONG_ARTIST_INDEX)
        return cursor, conn
    except Exception:
        return ()

def is_populated(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
    db_path: pathlib.Path = DEFAULT_DB_PATH
) -> bool:
    """Checks if the database containes data

    Args:
        db_type: the type of database being used
        db_path: the path to the database file for LOCAL
        
    Returns:
        bool: True if database has data, False otherwise
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError
    
    if not os.path.exists(db_path):
        return False

    # setup
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute('SELECT COUNT(*) FROM songs')
        count = cursor.fetchone()[0]
        conn.close()
        return count > 0
    except Exception:
        return False

def get_album_art_last_processed(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
) -> Optional[int]:
    """Get the timestamp when album art was last processed"""
    # setup
    db_accessories = _make_db_accessories()
    _, conn = db_accessories
    
    # find metadata
    if db_accessories:
        stamp = _get_metadata_timestamp(
            'album_art_last_processed',
            db_type,
            db_accessories
        )
        conn.close()
        return stamp
    
    return None
        
def set_album_art_last_processed(
    db_type: DB_TYPE = DB_TYPE.LOCAL
) -> None:
    """Set the album art last processed timestamp to now"""
    # setup
    db_accessories = _make_db_accessories()
    _, conn = db_accessories
    
    # set metadata
    if db_accessories:
        _set_metadata_timestamp(
            'album_art_last_processed',
            int(time()),
            db_type,
            db_accessories
        )
        conn.close()

def should_process_album_art(
    db_type: DB_TYPE = DB_TYPE.LOCAL,
) -> bool:
    """Check if album art processing is needed based on metadata field"""
    aa_last_processed = get_album_art_last_processed(db_type)
    if aa_last_processed is None:
        return True
    
    # setup
    db_accessories = _make_db_accessories()
    _, conn = db_accessories

    if db_accessories:
        # check if db has been updated
        data_last_processed = _get_metadata_timestamp(
            'last_processed',
            db_type,
            db_accessories
        )
        conn.close()
        
        # see which has been updated latest
        if data_last_processed is None:
            return True
        return data_last_processed > aa_last_processed
    
    return True # just to be safe

    



