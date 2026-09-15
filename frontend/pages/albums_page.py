import os
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, GLib, Adw # type: ignore

from backend.helpers import (
    get_all_album_metadata, should_show_missing_data_notice,
    dismiss_missing_data_notice
)
from backend.db import is_populated
from backend.constants import DB_TYPE
from ..widgets.album_button import create_album_button
from ..widgets.media_filters import MediaFilters


class AlbumsPage(Gtk.Box):
    """Page displaying album grid"""

    def __init__(self, toggle_bottom_bar_callback=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)

        # setup
        self.toggle_bottom_bar = toggle_bottom_bar_callback
        self.albums = []

        # create navigation view
        self.nav_view = Adw.NavigationView()
        self.nav_view.set_vexpand(True)
        self.nav_view.set_hexpand(True)
        self.append(self.nav_view)

        # load album data first so the notice + toolbar can be created
        self._load_albums()

        # dismissible "missing genres" notice
        self.notice_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.notice_row.add_css_class('missing-data-notice')

        self.notice_label = Gtk.Label()
        self.notice_label.set_hexpand(True)
        self.notice_label.set_halign(Gtk.Align.START)
        self.notice_row.append(self.notice_label)

        notice_filter_btn = Gtk.Button(label='Filter')
        notice_filter_btn.connect('clicked', self._on_notice_filter_clicked)
        self.notice_row.append(notice_filter_btn)

        notice_dismiss_btn = Gtk.Button()
        notice_dismiss_btn.set_icon_name('window-close-symbolic')
        notice_dismiss_btn.add_css_class('flat')
        notice_dismiss_btn.connect('clicked', self._on_dismiss_notice_clicked)
        self.notice_row.append(notice_dismiss_btn)

        # filters toolbar
        genre_options = sorted({
            g.strip() for a in self.albums for g in a['genres'].split(',') if g.strip()
        })
        artist_options = sorted({a['artist'] for a in self.albums})
        self.media_filters = MediaFilters(
            mode='albums',
            genre_options=genre_options,
            artist_options=artist_options,
            on_change=self._apply_filters,
            show_missing_data_toggle=True
        )

        # setup scrollable window
        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_policy(
            Gtk.PolicyType.NEVER,
            Gtk.PolicyType.AUTOMATIC
        )
        scrolled_window.add_css_class('page-area')
        scrolled_window.set_vexpand(True)

        # setup flowbox for responsive layout
        self.flowbox = Gtk.FlowBox()
        self.flowbox.set_valign(Gtk.Align.START)
        self.flowbox.set_max_children_per_line(6)
        self.flowbox.set_min_children_per_line(1)
        self.flowbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flowbox.set_column_spacing(0)
        self.flowbox.set_row_spacing(0)
        self.flowbox.set_homogeneous(True)
        scrolled_window.set_child(self.flowbox)

        # combine filters + notice + flowbox into the page content
        root_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root_content.append(self.media_filters)
        root_content.append(self.notice_row)
        root_content.append(scrolled_window)

        # create root navigation page
        root_page = Adw.NavigationPage()
        root_page.set_title("Albums")
        root_page.set_child(root_content)

        # push root page
        self.nav_view.push(root_page)

        # initial render
        self._populate_flowbox(self.albums)
        self._update_notice()

    def _load_albums(self) -> None:
        """Load album data from the database into self.albums"""
        albums = []
        if is_populated():
            albums = get_all_album_metadata()

        if len(albums) == 0 and self.toggle_bottom_bar:
            GLib.idle_add(self.toggle_bottom_bar)

        self.albums = albums

    def _populate_flowbox(self, albums: list) -> None:
        """Clears and repopulates the flowbox with buttons for the given albums"""
        while True:
            child = self.flowbox.get_first_child()
            if child is None:
                break
            self.flowbox.remove(child)

        for album in albums:
            button = create_album_button(album, self.nav_view)
            self.flowbox.append(button)

    def _is_missing_data(self, album: dict) -> bool:
        """True if the album has no genres or its art is the placeholder cover"""
        no_genres = not album['genres']
        no_art = os.path.basename(album['art_path']) == 'missing_album_cover.jpg'
        return no_genres or no_art

    def _update_notice(self) -> None:
        """Shows/hides the 'missing data' notice based on current data"""
        missing_count = sum(1 for a in self.albums if self._is_missing_data(a))
        if missing_count > 0 and should_show_missing_data_notice():
            plural = 's are' if missing_count != 1 else ' is'
            self.notice_label.set_label(f"{missing_count} album{plural} missing genres or cover art.")
            self.notice_row.set_visible(True)
        else:
            self.notice_row.set_visible(False)

    def _on_dismiss_notice_clicked(self, btn: Gtk.Button) -> None:
        """Permanently dismisses the 'missing data' notice"""
        dismiss_missing_data_notice()
        self.notice_row.set_visible(False)

    def _on_notice_filter_clicked(self, btn: Gtk.Button) -> None:
        """Applies the missing-data filter and hides the notice for now"""
        self.media_filters.set_missing_data_only(True)
        self.notice_row.set_visible(False)

    def _apply_filters(self, filters: dict) -> None:
        """Filters/sorts self.albums per the given filter state and
        repopulates the flowbox to match"""
        search = filters['search']
        genre = filters['genre']
        artist = filters['artist']

        filtered = self.albums
        if search:
            filtered = [
                a for a in filtered
                if search in a['album_name'].lower() or search in a['artist'].lower()
            ]
        if genre:
            filtered = [
                a for a in filtered
                if genre in [g.strip() for g in a['genres'].split(',')]
            ]
        if artist:
            filtered = [a for a in filtered if a['artist'] == artist]
        if filters['missing_data_only']:
            filtered = [a for a in filtered if self._is_missing_data(a)]

        sort = filters['sort']
        if sort == 'alphabetical':
            filtered = sorted(filtered, key=lambda a: a['album_name'].lower())
        elif sort == 'plays':
            filtered = sorted(
                filtered,
                key=lambda a: sum(s['metadata']['total_plays'] for s in a['songs']),
                reverse=True
            )
        elif sort == 'time':
            filtered = sorted(
                filtered,
                key=lambda a: sum(s['metadata']['total_elapsed_ms'] for s in a['songs']),
                reverse=True
            )

        self._populate_flowbox(filtered)

    def refresh(self) -> None:
        """Refresh the page by reloading albums from database"""
        self._load_albums()
        self._update_notice()
        self._apply_filters(self.media_filters.filters)
