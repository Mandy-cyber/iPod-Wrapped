"""Schema definitions for iPod Wrapped"""

SQLITE_SONGS_TABLE = '''
    CREATE TABLE IF NOT EXISTS songs (
        song TEXT NOT NULL,
        album TEXT NOT NULL,
        artist TEXT NOT NULL,
        genres TEXT,
        song_length_ms INTEGER,
        path TEXT,
        UNIQUE(song, artist, album)
    )
'''

SQLITE_PLAYS_TABLE = '''
    CREATE TABLE IF NOT EXISTS plays (
        timestamp INTEGER NOT NULL,
        elapsed_ms INTEGER,
        length_ms INTEGER,
        file_path TEXT,
        album TEXT,
        genres TEXT,
        artist TEXT,
        song TEXT,
        UNIQUE(timestamp, file_path)
    )
'''

# for stuff like e.g. last_processed_timestamp
SQLITE_METADATA_TABLE = """
CREATE TABLE IF NOT EXISTS processing_metadata (
    key TEXT PRIMARY KEY,
    value TEXT
)
"""

# column (name, type) per table, kept in sync with the CREATE TABLE
# statements above
TABLE_COLUMNS = {
    'songs': [
        ('song', 'TEXT'),
        ('album', 'TEXT'),
        ('artist', 'TEXT'),
        ('genres', 'TEXT'),
        ('song_length_ms', 'INTEGER'),
        ('path', 'TEXT'),
    ],
    'plays': [
        ('timestamp', 'INTEGER'),
        ('elapsed_ms', 'INTEGER'),
        ('length_ms', 'INTEGER'),
        ('file_path', 'TEXT'),
        ('album', 'TEXT'),
        ('genres', 'TEXT'),
        ('artist', 'TEXT'),
        ('song', 'TEXT'),
    ],
    'processing_metadata': [
        ('key', 'TEXT'),
        ('value', 'TEXT'),
    ],
}

SQLITE_PLAYS_TIMESTAMP_INDEX = '''
    CREATE INDEX IF NOT EXISTS idx_plays_timestamp
    ON plays(timestamp)
'''

SQLITE_PLAYS_SONG_ARTIST_INDEX = '''
    CREATE INDEX IF NOT EXISTS idx_plays_song_artist_album
    ON plays(song, artist, album)
'''