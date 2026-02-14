"""Helpers for interactions with database"""
import sqlite3
from typing import List, Dict, Optional, Tuple, Any
from .constants import DB_TYPE, BATCH_SIZE
from .schema import (
    SQLITE_SONGS_TABLE, SQLITE_PLAYS_TABLE, SQLITE_METADATA_TABLE,
    SQLITE_PLAYS_TIMESTAMP_INDEX, SQLITE_PLAYS_SONG_ARTIST_INDEX,
)

def _init_db(
    db_type: DB_TYPE,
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

    # create indices
    cursor.execute(SQLITE_PLAYS_TIMESTAMP_INDEX)
    cursor.execute(SQLITE_PLAYS_SONG_ARTIST_INDEX)

    conn.commit()

def _batch_add_to_db(
    songs_batch: List[dict],
    plays_batch: List[dict],
    db_type: DB_TYPE,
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
    
    # find unique song:artist keys
    unique_songs = {}
    for song in songs_batch:
        key = f"{song['song']}:{song['artist']}"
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
    
def _get_last_processed_timestamp(
    db_type: DB_TYPE,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> int:
    """Gets the last processed timestamp from the metadata table.
    
    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        
    Returns:
        int: the last processed timestamp, or 0 if none found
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
            "SELECT value FROM processing_metadata WHERE key = 'last_processed_timestamp'"
        )
        result = cursor.fetchone()
        return int(result[0]) if result else 0
    except sqlite3.OperationalError:
        return 0

def _update_last_processed_timestamp(
    timestamp: int,
    db_type: DB_TYPE,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Updates the last processed timestamp in the metadata table.
    
    Args:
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
           VALUES ('last_processed_timestamp', ?)""",
        (str(timestamp),)
    )
    conn.commit()
    
def _get_songs_from_db_batched(
    db_type: DB_TYPE,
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
    db_type: DB_TYPE,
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
        
def _get_songs_with_genres_batched(
    db_type: DB_TYPE,
    db_accessories: Optional[Tuple[Any, ...]] = None,
    batch_size: int = BATCH_SIZE * 2
):
    """Generator that yields batches of songs with genres from the database
    
    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL
        batch_size: the number of songs to fetch per batch
        
    Yields:
        List: song dicts with keys: song, artist, genres
    """
    # check
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError
    
    if db_accessories is None:
        raise ValueError
    
    # setup
    cursor, _ = db_accessories
    cursor.execute(
        "SELECT song, artist, genres FROM songs WHERE genres IS NOT NULL AND genres != ''"
    )
    
    # execute
    while True:
        rows = cursor.fetchmany(batch_size)
        if not rows:
            break
        
        yield [
            {'song': row[0], 'artist': row[1], 'genres': row[2]}
            for row in rows
        ]

def _get_existing_song_keys(
    db_type: DB_TYPE,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> set:
    """Returns a set of 'song:artist' keys for all songs in the database.

    Args:
        db_type: the type of database being used
        db_accessories: database-specific accessories (cursor, conn) for LOCAL

    Returns:
        set: all existing song:artist keys
    """
    # checks
    if db_type != DB_TYPE.LOCAL:
        raise NotImplementedError

    if db_accessories is None:
        raise ValueError

    # execute
    cursor, _ = db_accessories
    cursor.execute('SELECT song, artist FROM songs')
    return {f"{row[0]}:{row[1]}" for row in cursor.fetchall()}

def _batch_update_genres(
    updates: List[Tuple[str, str, str]],
    db_type: DB_TYPE,
    db_accessories: Optional[Tuple[Any, ...]] = None
) -> None:
    """Batch update genres for multiple songs
    
    Args:
        updates: the list of (new_genres, song, artist) tuples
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
        'UPDATE songs SET genres = ? WHERE song = ? AND artist = ?',
        updates
    )
    conn.commit()





