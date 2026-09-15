import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, GLib, Gio

from backend.helpers import get_all_songs_metadata, ms_to_mmss
from backend.db import is_populated
from ..widgets.songs_table import create_song_store, create_song_selection_model, create_songs_table, Song
from ..widgets.media_info import display_media_info
from ..widgets.media_filters import MediaFilters
from ..constants import SORT_COLUMN_KEYS


class SongsPage(Gtk.Box):
    """Page displaying songs list"""
    def __init__(self, toggle_bottom_bar_callback=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # setup
        self.toggle_bottom_bar = toggle_bottom_bar_callback
        self.selected_song_index = None
        self.songs = []

        self.add_css_class('songs-page')
        self.set_vexpand(True)
        self.set_hexpand(True)

        # setup store + models
        self.store: Gio.ListStore = create_song_store()
        self.selection, self.sort_model = create_song_selection_model(self.store)

        # load album data first so the notice + toolbar can be created
        self._load_songs()

        # filters toolbar
        genre_options = sorted({
            g.strip() for s in self.songs for g in s['metadata']['genres'].split(',') if g.strip()
        })
        artist_options = sorted({s['artist'] for s in self.songs})
        self.media_filters = MediaFilters(
            mode='songs',
            genre_options=genre_options,
            artist_options=artist_options,
            on_change=self._apply_filters,
            show_missing_data_toggle=False
        )
        self.append(self.media_filters)

        # song info display (initially hidden)
        self.song_info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.song_info_box.add_css_class('song-info-container')
        self.song_info_box.set_visible(False)
        self.append(self.song_info_box)

        # scrolled window for table
        self.scrolled_window = Gtk.ScrolledWindow()
        self.scrolled_window.set_policy(
            Gtk.PolicyType.NEVER,
            Gtk.PolicyType.AUTOMATIC
        )
        self.scrolled_window.add_css_class('page-area')
        self.scrolled_window.set_vexpand(True)

        # create table
        self.songs_table, self.songs_columns = create_songs_table(
            self.selection,
            self.sort_model,
            scroll_to_top_callback=self._scroll_to_top,
            show_columns={'title': True, 'artist': True, 'album': True, 'duration': True, 'plays': False, 'time': False}
        )
        self.scrolled_window.set_child(self.songs_table)
        self.append(self.scrolled_window)

        # selection changed signal
        self.selection.connect('selection-changed', self._on_selection_changed)

    def _load_songs(self) -> None:
        """Load songs into the songs store"""
        songs = []
        if is_populated():
            songs = get_all_songs_metadata()

        if len(songs) == 0 and self.toggle_bottom_bar:
            GLib.idle_add(self.toggle_bottom_bar)
        else:
            self.songs = songs
            for song in songs:
                song_obj = Song(
                    title=song['title'],
                    artist=song['artist'],
                    album=song['album'],
                    duration=ms_to_mmss(song['duration']),
                    total_plays=song['metadata']['total_plays'],
                    total_elapsed_ms=song['metadata']['total_elapsed_ms']
                )
                self.store.append(song_obj)

            if len(songs) > 0:
                GLib.idle_add(self._select_first_song)

    def _select_first_song(self) -> bool:
        """Selects the first song in the table and retriggers display"""
        if self.store.get_n_items() > 0:
            self.selection.set_selected(0)
            self._update_song_display()
        return False

    def _update_song_display(self) -> None:
        """Update the song info display based on current selection"""
        selected = self.selection.get_selected_item()
        if selected is None:
            self.song_info_box.set_visible(False)
            self.selected_song_index = None
            return

        selected_pos = self.selection.get_selected()

        # find song data
        song_data = None
        if isinstance(selected, Song):
            for song in self.songs:
                if (song['title'] == selected.title and
                    song['artist'] == selected.artist and
                    song['album'] == selected.album):
                    song_data = song
                    self.selected_song_index = selected_pos
                    break

        if song_data:
            # clear box
            child = self.song_info_box.get_first_child()
            while child:
                self.song_info_box.remove(child)
                child = self.song_info_box.get_first_child()

            # rebuild
            song_info_widget = display_media_info(song_data, window=self.get_root())
            self.song_info_box.append(song_info_widget)
            self.song_info_box.set_visible(True)

    def _on_selection_changed(self, selection: Gtk.SingleSelection, position: int, n_items: int) -> None:
        """Handle selection change in the table"""
        self._update_song_display()

    def _scroll_to_top(self) -> None:
        """Scroll to the top of the table"""
        vadj = self.scrolled_window.get_vadjustment()
        if vadj:
            vadj.set_value(0)

    def refresh(self) -> None:
        """Refresh the page by reloading songs from database"""
        self.store.remove_all()
        self.song_info_box.set_visible(False)
        self.selected_song_index = None
        self._load_songs()
        self._apply_filters(self.media_filters.filters)

    def _apply_filters(self, filters: dict) -> None:
        """Filters/sorts self.songs per the given filter state and
        rebuilds the store to match"""
        search = filters['search']
        genre = filters['genre']
        artist = filters['artist']

        filtered = self.songs
        if search:
            filtered = [
                s for s in filtered
                if search in s['title'].lower() or search in s['artist'].lower()
            ]
        if genre:
            filtered = [
                s for s in filtered
                if genre in [g.strip() for g in s['metadata']['genres'].split(',')]
            ]
        if artist:
            filtered = [s for s in filtered if s['artist'] == artist]

        self.store.remove_all()
        for song in filtered:
            self.store.append(Song(
                title=song['title'],
                artist=song['artist'],
                album=song['album'],
                duration=ms_to_mmss(song['duration']),
                total_plays=song['metadata']['total_plays'],
                total_elapsed_ms=song['metadata']['total_elapsed_ms']
            ))

        # reuse the existing column-sorter
        column_key = SORT_COLUMN_KEYS.get(filters['sort'])
        column = self.songs_columns.get(column_key) if column_key else None
        if column is not None:
            order = Gtk.SortType.DESCENDING if filters['sort'] in ('plays', 'time') else Gtk.SortType.ASCENDING
            self.songs_table.sort_by_column(column, order)
        else:
            self.songs_table.sort_by_column(None, Gtk.SortType.ASCENDING)

        # selection index is unchanged but its content may not be
        self._update_song_display()
