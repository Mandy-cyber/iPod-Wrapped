import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, GLib, Adw

from backend import grab_all_metadata, has_data


class PlaylistsPage(Gtk.ScrolledWindow):
    """Page for displaying and creating playlists"""
    
    def __init__(self, db_type: str, db_path: str, album_art_dir: str, toggle_bottom_bar_callback=None):
        super().__init__()
        
        # setup
        self.toggle_bottom_bar = toggle_bottom_bar_callback
        self.db_type = db_type
        self.db_path = db_path
        self.album_art_dir = album_art_dir

        self.add_css_class('page-area')
        self.add_css_class('playlists-page')
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        
        # paned - left
        sw_left = Gtk.ScrolledWindow()
        sw_left.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        sw_left.add_css_class('playlist-list-scrolled')

        self.left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.left_box.set_size_request(215, -1)
        self.left_box.add_css_class('playlist-list-pane')
        sw_left.set_child(self.left_box)
        
        # paned - right
        sw_right = Gtk.ScrolledWindow()
        sw_right.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        
       # TODO: add song table to right pane
       
       
        # finish paned setup
        paned.set_start_child(sw_left)
        paned.set_end_child(sw_right)
        paned.set_position(100)
        paned.set_resize_start_child(True)
        paned.set_resize_end_child(False)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        
        self.set_child(paned)
        
    
    
    def refresh(self) -> None:
        """Refresh the page by reloading playlists"""
        pass