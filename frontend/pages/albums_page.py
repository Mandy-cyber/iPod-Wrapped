import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, GLib, Adw # type: ignore

from backend.helpers import get_all_album_metadata
from backend.db import is_populated
from backend.constants import DB_TYPE
from frontend.constants import DEFAULT_ALBUM_IMAGE_SIZE
from ..widgets.album_button import create_album_button


class AlbumsPage(Gtk.Box):
    """Page displaying album grid"""

    def __init__(self, toggle_bottom_bar_callback=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)

        # setup
        self.IMAGE_SIZE = DEFAULT_ALBUM_IMAGE_SIZE
        self.toggle_bottom_bar = toggle_bottom_bar_callback

        # create navigation view
        self.nav_view = Adw.NavigationView()
        self.nav_view.set_vexpand(True)
        self.nav_view.set_hexpand(True)
        self.append(self.nav_view)

        # setup scrollable window
        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_policy(
            Gtk.PolicyType.NEVER,
            Gtk.PolicyType.AUTOMATIC
        )
        scrolled_window.add_css_class('page-area')

        # setup flowbox for responsive layout
        self.flowbox = Gtk.FlowBox()
        self.flowbox.set_valign(Gtk.Align.START)
        self.flowbox.set_max_children_per_line(30)
        self.flowbox.set_min_children_per_line(1)
        self.flowbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flowbox.set_column_spacing(0)
        self.flowbox.set_row_spacing(0)
        self.flowbox.set_homogeneous(True)
        scrolled_window.set_child(self.flowbox)

        # create root navigation page
        root_page = Adw.NavigationPage()
        root_page.set_title("Albums")
        root_page.set_child(scrolled_window)

        # push root page
        self.nav_view.push(root_page)

        # load albums
        self._load_albums()

    def _load_albums(self) -> None:
        """Load and display albums from database"""
        albums = []
        if is_populated():
            albums = get_all_album_metadata()

        if len(albums) == 0 and self.toggle_bottom_bar:
            GLib.idle_add(self.toggle_bottom_bar)
        else:
            self.albums = albums
            for album in albums:
                button = create_album_button(album, self.nav_view, self.IMAGE_SIZE)
                self.flowbox.append(button)

    def refresh(self) -> None:
        """Refresh the page by reloading albums from database"""
        while True:
            child = self.flowbox.get_first_child()
            if child is None:
                break
            self.flowbox.remove(child)

        self._load_albums()
