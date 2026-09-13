import os
import re
import json
import sqlite3
import mutagen
import pandas as pd
import requests
import pathlib
from time import sleep
from typing import Dict, Optional, List, Set, Tuple

from .constants import *
from .constants import DEFAULT_DB_PATH
from .creds_manager import get_credentials
from .cache import _load_genre_cache, _save_genre_cache

from .helpers import (
    _extract_song_path,
    _find_playback_logs,
    _find_rockbox_device,
    _find_music_directory,
    _list_dir_song_paths,
    _fix_filenames_in_db,
    _merge_duplicate_genres
)
from .db import (
    _init_db,
    _batch_add_to_db,
    _get_metadata_timestamp,
    _set_metadata_timestamp,
    _get_existing_song_keys
)

class LogParser:
    """Parses a rockbox playback.log file associating data with
    metadata from last.fm"""
    
    def __init__(self, db_type: DB_TYPE = DB_TYPE.LOCAL, db_path: pathlib.Path = DEFAULT_DB_PATH):
        """Initializes the LogParser with the chosen database type
        
        Args:
            db_type (DB_TYPE): the type of database to use. Defaults to local.
            db_path (pathlib.Path): the path to the database to use if local. Default provided.
        """
        # setup database
        self.db_type = db_type
        self.db_path = db_path
        
        if db_type == DB_TYPE.LOCAL:
            self._setup_local_db()
        else:
            raise NotImplementedError
        
        # locations
        self.remote_log_locations = _find_playback_logs()
        self.local_log_location = os.path.join(STORAGE_DIR, 'playback.log')
        self.music_dir = _find_music_directory()
        
        # setup lastfm
        creds = get_credentials()
        if not creds or not creds.get('last_fm'):
            raise ValueError('Last.fm API credentials not configured. Please add them in Settings.')
        
        self.api_key = creds['last_fm'].get('api_key')
        self.shared_secret = creds['last_fm'].get('shared_secret')
        if not self.api_key or not self.shared_secret:
            raise ValueError('Last.fm API credentials not configured. Please add them in Settings.')
        
        # setup helper data
        self.seen_songs: Set[str] = set()
        self.failed_entries: List[str] = []
        self.failed_albums: Dict[str, bool] = dict()
        
    def _setup_local_db(self) -> None:
        """Setup SQLite local database"""
        self.conn = sqlite3.connect(self.db_path)
        self.cursor = self.conn.cursor()
        _init_db(self.db_type, (self.cursor, self.conn))
    
    def _combine_logs(self) -> None:
        """Merges new entries from the rockbox device's playback log(s)
        into the locally stored copy (handles rockbox rotating the log
        into playback_0001.log, playback_0002.log, etc.)."""
        # setup
        if not self.remote_log_locations:
            return

        existing_entries: Set[str] = set()
        existing_headers: Set[str] = set()
        if os.path.exists(self.local_log_location):
            # read existing local entries + headers
            with open(
                self.local_log_location, 'r', encoding='utf-8',
                errors='replace') as f:
                for line in f:
                    line = line.strip()
                    (existing_headers if line.startswith('#') else existing_entries).add(line)

        # read new entries across all remote logs, oldest to newest
        new_headers = []
        new_entries = []
        for remote_log_location in self.remote_log_locations:
            with open(remote_log_location, 'r', encoding='utf-8', errors='replace') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('#'):
                        if line not in existing_headers and line not in new_headers:
                            new_headers.append(line)
                    elif line and line not in existing_entries:
                        new_entries.append(line)
                        existing_entries.add(line)

        # add new headers & entries to local log
        if new_entries:
            with open(self.local_log_location, 'a', encoding='utf-8') as f:
                for header in new_headers:
                    f.write(header + '\n')
                for entry in new_entries:
                    f.write(entry + '\n')
            print(f"Appended {len(new_entries)} new plays to local playback.log")
        elif not os.path.exists(self.local_log_location):
            # nothing parseable found, but no local log yet either -
            # copy remote log(s) over as-is so nothing is lost
            with open(self.local_log_location, 'wb') as out_f:
                for remote_log_location in self.remote_log_locations:
                    with open(remote_log_location, 'rb') as in_f:
                        out_f.write(in_f.read())
            print("Created initial local playback.log from Rockbox device")
    
    def _is_valid_track_filename(self, filename: str) -> bool:
        """Checks if the filename has a valid audio extension

        Args:
            filename (str): the filename to check

        Returns:
            bool: True if valid, False otherwise
        """
        return any(filename.endswith(ext) for ext in SONG_EXTENSIONS)

    def _is_corrupted_metadata(self, text: str) -> bool:
        """Checks if text looks like corrupted log data

        Args:
            text (str): the text to check

        Returns:
            bool: True if corrupted, False otherwise
        """
        return ':' in text or text.isdigit() or len(text) == 0

    def _fix_explicit_label(self, name: str) -> str:
        """Repairs an album/song name whose '(Explicit)' tag got truncated
        by the rockbox log (e.g. '... (Exp' -> '... (Explicit)')

        Args:
            name (str): the name to fix

        Returns:
            str: the fixed name
        """
        if '(Exp' in name:
            name = f"{name.split(' (Exp')[0]} (Explicit)"
        return name

    def _clean_song(self, song: str) -> str:
        """Attempts to properly format the song title, removing
        unnecessary info

        Args:
            song (str): the song name to clean

        Returns:
            str: the 'cleaned' song name
        """
        # remove file extension first
        song_wout_ext = song
        for ext in SONG_EXTENSIONS:
            if song.endswith(ext):
                song_wout_ext = song[:-len(ext)]
                break

        # remove track number prefix (e.g., "01. ", "1 ", or "1-01. ")
        parts = song_wout_ext.split('.', 1)
        if len(parts) == 2:
            prefix = parts[0].strip()
            if prefix.isdigit() or re.match(r'^\d+-\d+$', prefix):
                song_wout_ext = parts[1]

        return self._fix_explicit_label(song_wout_ext.strip())

    def _extract_song_from_filename(self, track_filename: str) -> str:
        """Extracts song title from track filename

        Args:
            track_filename (str): the full track filename

        Returns:
            str: the extracted song title
        """
        if ' - ' in track_filename:
            # (e.g., "Artist - Song" or "Artist - Album - 01 Song")
            parts = track_filename.split(' - ')
            if len(parts) >= 3:
                # assume "Artist - Album - Song" format
                song = self._clean_song(' - '.join(parts[2:]))
            else:
                song = self._clean_song(parts[1])
        elif '-' in track_filename:
            song = self._clean_song(track_filename.split('-', 1)[1])
        elif '_' in track_filename:
            song = self._clean_song(track_filename.split('_', 1)[1])
        else:
            # no separator, use whole filename
            song = self._clean_song(track_filename)
        return song
                    
    def _parse_track_info(self, path: str) -> tuple:
        """Parses track info from the given path.

        Args:
            path (str): a path in the rockbox log

        Returns:
            tuple: (album, artist, song) found from the path
        """
        path_sections = path.split('/')[1:]
        try:
            # find music directory
            music_idx = next(i for i in range(len(path_sections) - 1, -1, -1) 
                            if path_sections[i].lower() == 'music')
            adjusted_sections = path_sections[music_idx + 1:]
            num_sections = len(adjusted_sections)
            if num_sections < 1:
                raise ValueError(f"Not enough sections after Music: {path}")
            
            # validate filename
            track_filename = adjusted_sections[-1]
            if not self._is_valid_track_filename(track_filename):
                raise ValueError(f"Track filename missing valid extension: {track_filename}")
            
            # determine artist + album
            if num_sections == 1:
                # (/Music/Track.ext) - parse from filename
                if ' - ' in track_filename:
                    parts = track_filename.split(' - ')
                    artist = parts[0].strip()
                    album = self._fix_explicit_label(parts[1].strip()) if len(parts) >= 3 else "Unknown Album"
                else:
                    artist, album = "Unknown Artist", "Unknown Album"
                    
            elif num_sections == 2:
                # (/Music/FolderName/Track.ext) - parse from filename or folder
                folder_name = adjusted_sections[0].strip()
                folder_lower = folder_name.lower()
                
                if folder_lower in {"various artists", "soundtracks", "compilations"}:
                    # artist from filename if possible
                    artist = (track_filename.split(' - ', 1)[0].strip() 
                            if ' - ' in track_filename and len(track_filename.split(' - ', 1)) >= 2 
                            else folder_name)
                    album = folder_name
                elif ' - ' in folder_name:
                    # "Artist - Album" format
                    parts = folder_name.split(' - ', 1)
                    artist = parts[0].strip()
                    album = self._fix_explicit_label(parts[1].strip())
                else:
                    artist = album = folder_name
            else:
                # (/Music/Artist/Album/Track.ext) - the golden lovely structure
                artist = adjusted_sections[0].strip()
                album = self._fix_explicit_label(adjusted_sections[1].strip())

            if self._is_corrupted_metadata(artist):
                raise ValueError(f"Artist looks corrupted: {artist}")

            song = self._extract_song_from_filename(track_filename)

            if not song or song.lower() in SONG_EXTENSIONS:
                raise ValueError(f"Invalid song title: {song}")
            
            return album, artist, song
            
        except StopIteration:
            # fallback: no Music directory found
            if len(path_sections) < 5:
                raise ValueError(f"Path doesn't have enough sections: {path}")
            
            artist = path_sections[2].strip()
            album = self._fix_explicit_label(path_sections[3].strip())
            song = path_sections[4].split('-')[1]
            return album, artist, song
    
    def _find_album_genres(self, entry: tuple) -> str:
        """Finds the genres associated with the given album
        Args:
            entry (tuple): (artist, album) to find the genres for
        Returns:
            str: the genres associated with the given album
        """
        # setup
        artist, album = entry
        album_key = f"{album}:{artist}"
        if album_key in self.failed_albums:
            return ""
        
        max_retries = 5
        base_delay = 0.4
        
        for attempt in range(max_retries):
            try:
                sleep(base_delay)
                
                # make request to last.fm for album info
                resp = requests.get(
                    f"{lastfm_root}/2.0/",
                    params={
                        'method': 'album.getInfo',
                        'api_key': self.api_key,
                        'artist': artist,
                        'album': album.replace(" (Explicit)", ""),
                        'autocorrect': 1,
                        'format': 'json'
                    },
                    timeout=10
                )
                
                # check if getting rate limited or whatnot
                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt < max_retries - 1:
                        backoff_time = base_delay * (2 ** attempt)
                        print(f"Rate limited or server error (status {resp.status_code}), retrying in {backoff_time}s...")
                        sleep(backoff_time)
                        continue
                    else:
                        raise requests.exceptions.HTTPError(f"Max retries exceeded with status {resp.status_code}")
                
                resp.raise_for_status()
                
                # extract + normalize tags
                data = resp.json()
                album_data = data.get('album')
                if not isinstance(album_data, dict):
                    self.failed_albums[album_key] = True
                    return ""

                tags = album_data.get('tags')
                tag_list = tags.get('tag', []) if isinstance(tags, dict) else []
                if isinstance(tag_list, dict):
                    tag_list = [tag_list]

                # choose valid genres
                album_genres = [
                    tag['name'].lower().strip()
                    for tag in tag_list
                    if isinstance(tag, dict) and tag.get('name', '').lower().strip() in ALL_GENRES
                ]
                result = ','.join(album_genres)
                if result:
                    print(f"Found genres for '{album}' by {artist}")
                return result
                
            except (requests.exceptions.RequestException, json.JSONDecodeError) as e:
                # handling any exceptions
                if attempt < max_retries - 1:
                    backoff_time = base_delay * (2 ** attempt)
                    print(f"Request failed ({type(e).__name__}), retrying in {backoff_time}s...")
                    sleep(backoff_time)
                else:
                    print(f"Failed to find genres for album '{album}' by {artist} after {max_retries} attempts")
                    self.failed_albums[album_key] = True
                    return ""
            except Exception as e:
                print(f"Failed to find genres for album '{album}' by {artist}: {e}")
                self.failed_albums[album_key] = True
                return ""
        
        return ""
                    
    def _log_line_to_db_entries(self, log_entry: str) -> Optional[Tuple[Optional[dict], dict]]:
        """Parses the given line/log entry, gathers required metadata,
        and returns two potential DB entries (does not add to the db).
        
        Args:
            log_entry (str): a line in the playback.log
        Returns:
            Optional[Tuple]: (songs_table_entry, plays_table_entry) or
            None if failed.
        """
        match = re.match(RBOX_LOG_PATTERN, log_entry.strip())
        if not match:
            return None
        
        try:
            # setup
            album, artist, song = self._parse_track_info(str(match.group(4)))
            album_key = f"{album}:{artist}"
            song_key = f"{song}:{artist}:{album}"
            
            # find genre info by album
            if album_key in self.genre_data:
                genres = self.genre_data[album_key]
            else:
                genres = self._find_album_genres((artist, album))
                self.genre_data[album_key] = genres
                
            # extract additional data
            timestamp  = int(match.group(1))
            elapsed_ms = int(match.group(2))
            length_ms = int(match.group(3))
            
            # create song table entry
            song_entry = None
            if song_key not in self.seen_songs:
                song_path = _extract_song_path(str(match.group(4)))

                song_entry = {
                    "song": song,
                    "album": album,
                    "artist": artist,
                    "genres": genres,
                    "song_length_ms": length_ms,
                    "path": song_path
                }
                self.seen_songs.add(song_key)
                
            # create play table entry
            play_entry = {
                'timestamp': timestamp,
                'elapsed_ms': elapsed_ms,
                'length_ms': length_ms,
                'file_path': str(match.group(4)),
                'album': album,
                'genres': genres,
                'artist': artist,
                'song': song
            }
            return (song_entry, play_entry)
        except Exception as e:
            self.failed_entries.append(log_entry)

    def _logs_to_db(self) -> None:
        """Converts the log entries, adding them to the configured database."""
        # load cache + timestamp
        self.genre_data = _load_genre_cache()
        last_timestamp = _get_metadata_timestamp(
            'last_processed',
            self.db_type,
            (self.cursor, self.conn)
        )
        print(f"Resuming from timestamp: {last_timestamp}")
        
        # batch process entries
        songs_batch = []
        plays_batch = []
        max_timestamp = last_timestamp
        total_processed = 0
        
        def process_log_lines():
            """Generator that yields log lines for processing."""
            with open(self.local_log_location, 'r', encoding='utf-8', errors='replace') as f:
                for line in f:
                    if not line.startswith('#'):
                        yield line.strip()
        
        for log_entry in process_log_lines():
            # check valid format
            match = re.match(RBOX_LOG_PATTERN, log_entry)
            if not match:
                continue
            
            # check if already processed
            timestamp = int(match.group(1))
            if timestamp <= last_timestamp:
                continue
            
            # process entry
            result = self._log_line_to_db_entries(log_entry)
            if result:
                song_entry, play_entry = result
                
                if song_entry:
                    songs_batch.append(song_entry)
                plays_batch.append(play_entry)
                
                max_timestamp = max(max_timestamp, timestamp)
                total_processed += 1
                
                # process batch when it reaches limit
                if len(plays_batch) >= BATCH_SIZE:
                    _batch_add_to_db(
                        songs_batch, 
                        plays_batch, 
                        self.db_type,
                        (self.cursor, self.conn)
                    )
                    _set_metadata_timestamp(
                        'last_processed',
                        max_timestamp,
                        self.db_type,
                        (self.cursor, self.conn)
                    )
                    print(f"Processed batch of {len(plays_batch)} entries")
                    
                    songs_batch.clear()
                    plays_batch.clear()
        
        # process any remaining at end (i.e. partial batch)
        if plays_batch:
            _batch_add_to_db(
                songs_batch, 
                plays_batch, 
                self.db_type,
                (self.cursor, self.conn)
            )
            _set_metadata_timestamp(
                'last_processed',
                max_timestamp,
                self.db_type,
                (self.cursor, self.conn)
            )
            print(f"Processed final batch: {total_processed} entries")
        
        # save genre cache
        _save_genre_cache(self.genre_data)
        
        # housekeeping
        print(f"Total entries processed: {total_processed}")
        print(f"Failed {len(self.failed_entries)} entries:\n")
        {print(failed) for failed in self.failed_entries}

    def _read_track_length_ms(self, path: str) -> Optional[int]:
        """Reads a track's actual duration from its audio metadata

        Args:
            path (str): filesystem path to the audio file

        Returns:
            Optional[int]: the track length in ms, or None if unreadable
        """
        try:
            audio = mutagen.File(path)
            if audio is None or audio.info is None:
                return None
            return int(audio.info.length * 1000)
        except Exception:
            return None

    def _process_filesystem_songs(self) -> None:
        """Process all songs from the filesystem and adds
        them to the database (for songs that are unplayed)
        """
        # setup
        print("Processing all songs from filesystem...")

        # load existing songs from db
        existing_keys = _get_existing_song_keys(self.db_type, (self.cursor, self.conn))
        self.seen_songs.update(existing_keys)

        self.genre_data = _load_genre_cache()
        all_song_paths = _list_dir_song_paths(self.music_dir or "")
        songs_batch = []
        added_count = 0
        
        for song_path in all_song_paths:
            try:
                # parse info
                album, artist, song = self._parse_track_info(song_path)
                song_key = f"{song}:{artist}:{album}"

                # check if seen
                if song_key in self.seen_songs:
                    continue

                # find genre info by album
                album_key = f"{album}:{artist}"
                if album_key in self.genre_data:
                    genres = self.genre_data[album_key]
                else:
                    genres = self._find_album_genres((artist, album))
                    self.genre_data[album_key] = genres

                # add to batch
                entry = {
                    "song": song,
                    "album": album,
                    "artist": artist,
                    "genres": genres,
                    "song_length_ms": self._read_track_length_ms(song_path),
                    "path": _extract_song_path(song_path)
                }
                songs_batch.append(entry)
                self.seen_songs.add(song_key)
                added_count += 1
                
                # process batch when ready
                if len(songs_batch) >= BATCH_SIZE:
                    _batch_add_to_db(
                        songs_batch,
                        [],  # no plays obvs
                        self.db_type,
                        (self.cursor, self.conn)
                    )
                    print(f"Processed batch of {len(songs_batch)} songs")
                    songs_batch = []
                    
            except ValueError as e:
                continue
        
        # process final partial batch
        if songs_batch:
            _batch_add_to_db(
                songs_batch,
                [],
                self.db_type,
                (self.cursor, self.conn)
            )
        
        # save genre cache
        _save_genre_cache(self.genre_data)
        print(f"Added {added_count} songs from filesystem that weren't in playback.log")
    
    def clean_db_songs(self) -> None:
        """Cleans songs in the database by:
        
        - fixing any truncated filenames
        - consolidating genre names
        - ...
        """
        if not self.music_dir:
            return
        
        # fixes
        _fix_filenames_in_db(self.music_dir, self.db_type, (self.cursor, self.conn))
        _merge_duplicate_genres(self.db_type, (self.cursor, self.conn))
        
    def run(self) -> dict:
        """Runs the log parser, returning a success of error dict"""
        # check connected device
        if not _find_rockbox_device():
            print("Could not find a Rockbox device. Make sure it is connected via USB")
            return {"error": "Could not find Rockbox device. Make sure it is connected & mounted."}
        
        # steps
        try:
            self._combine_logs()
            self._logs_to_db()
            if self.music_dir:
                self._process_filesystem_songs()
                self.clean_db_songs()
        except Exception as e:
            print(f"ERROR: {e}")
            return {"error": "Something went wrong. Please try again later"}
        
        # cleanup
        self.close()
        return {"success": "Successfully synced your listening history!"}
    
    def close(self):
        """Close database connection (for SQLite)"""
        if self.db_type == DB_TYPE.LOCAL and hasattr(self, 'conn'):
            self.conn.close()
            print("All done! Database connection closing...")    
    
if __name__ == "__main__":
    parser = LogParser()
    parser.run()
            
        
        
    
    
    
    