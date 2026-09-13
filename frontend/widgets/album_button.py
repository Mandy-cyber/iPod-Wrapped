import cairo
import hashlib
import math
import os
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_foreign('cairo')
from gi.repository import Gtk, Gdk, Gio, Pango, GdkPixbuf, Adw, GLib

from backend.constants import ROUNDED_ART_CACHE_DIR
from backend.helpers import get_all_songs_metadata, ms_to_mmss
from frontend.constants import ALBUM_ART_TEXTURE_SIZE, ALBUM_ART_MIN_SIZE, ALBUM_ART_MAX_SIZE
from .songs_table import create_song_store, create_song_selection_model, create_songs_table, Song
from .media_info import display_media_info
from .responsive_square import SquareBox

def create_album_button(album_info: dict, nav_view: Adw.NavigationView) -> Gtk.Button:
    """Creates a button with Album Art, Name, and Artist.

    Args:
        album_info (dict): Album metadata containing art, name, artist, genres, songs
        nav_view (Adw.NavigationView): Navigation view to push detail page onto

    Returns:
        Gtk.Button: The button with album art and info
    """
    art, name, artist, _, _ = album_info.values()
    button = Gtk.Button()
    button.add_css_class('album-button')

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.set_spacing(5)

    texture = __round_image(art, ALBUM_ART_TEXTURE_SIZE, 5)
    picture = Gtk.Picture.new_for_paintable(texture)
    picture.set_content_fit(Gtk.ContentFit.CONTAIN)

    # keeps the art square while letting it grow with the window
    art_frame = SquareBox(ALBUM_ART_MIN_SIZE, ALBUM_ART_MAX_SIZE, picture)
    art_frame.set_hexpand(True)

    # setup labels (will truncate with '...')
    name_label = Gtk.Label(label=name)
    name_label.set_ellipsize(Pango.EllipsizeMode.END)
    name_label.set_max_width_chars(12)
    name_label.set_justify(Gtk.Justification.CENTER)
    name_label.add_css_class('album-name-label')

    artist_label = Gtk.Label(label=artist)
    artist_label.set_ellipsize(Pango.EllipsizeMode.END)
    artist_label.set_max_width_chars(12)
    artist_label.set_justify(Gtk.Justification.CENTER)
    artist_label.add_css_class('album-artist-label')

    # add widgets to box
    box.append(art_frame)
    box.append(name_label)
    box.append(artist_label)

    button.set_child(box)
    button.connect("clicked", lambda btn: _show_album_info(album_info, nav_view))
    return button

def _show_album_info(album_info: dict, nav_view: Adw.NavigationView) -> None:
    """Shows the given album info when an album cover is clicked"""
    # setup
    art_path, album_name, artist, genres, _ = album_info.values()

    # create store + models
    store: Gio.ListStore = create_song_store()
    selection, sort_model = create_song_selection_model(store)

    # main content box (song info + table)
    content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    content_box.set_vexpand(True)
    content_box.set_hexpand(True)

    # song info display (initially hidden)
    song_info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    song_info_box.add_css_class('song-info-container')
    song_info_box.add_css_class('album-pg-song-info-container')
    song_info_box.set_visible(False)
    content_box.append(song_info_box)

    # scrolled window for table
    scrolled_window = Gtk.ScrolledWindow()
    scrolled_window.set_policy(
        Gtk.PolicyType.NEVER,
        Gtk.PolicyType.AUTOMATIC
    )
    scrolled_window.set_vexpand(True)

    # create table
    songs_table: Gtk.ColumnView = create_songs_table(selection, sort_model, show_columns={'title': True, 'artist': False, 'album': False, 'duration': True})
    songs_table.add_css_class('album-pg-songs-table')
    scrolled_window.set_child(songs_table)
    content_box.append(scrolled_window)

    # header bar
    toolbar_view = Adw.ToolbarView()
    toolbar_view.set_content(content_box)
    header_bar = Adw.HeaderBar()
    header_bar.set_show_end_title_buttons(False)
    header_bar.set_show_start_title_buttons(False)
    toolbar_view.add_top_bar(header_bar)

    # navigation page on top of main page
    detail_page = Adw.NavigationPage()
    detail_page.set_title(f"{album_name} - {artist}")
    detail_page.set_child(toolbar_view)

    # load songs
    songs_data = _load_album_songs(album_name, store)

    # this card always shows the album itself, not whichever song is
    # selected in the table!!
    album_media_info = {
        'title': album_name,
        'artist': artist,
        'album': album_name,
        'duration': 0,
        'metadata': {
            'genres': genres,
            'art_path': art_path,
            'total_elapsed_ms': sum(s['metadata']['total_elapsed_ms'] for s in songs_data),
            'total_plays': sum(s['metadata']['total_plays'] for s in songs_data),
        }
    }
    media_info_widget = display_media_info(album_media_info, scope='album', window=nav_view.get_root())
    song_info_box.append(media_info_widget)
    song_info_box.set_visible(True)

    # auto-select first song row (just for a sensible default highlight)
    if len(songs_data) > 0 and store.get_n_items() > 0:
        GLib.idle_add(lambda: selection.set_selected(0) or False)

    # push onto navigation stack
    nav_view.push(detail_page)

def _load_album_songs(album_name: str, store: Gio.ListStore):
    """Load songs of the given album into the songs store

    Returns:
        list: The songs data loaded from the database
    """
    songs = get_all_songs_metadata(filters={'album': album_name})
    for song in songs:
        song_obj = Song(
            title=song['title'],
            duration=ms_to_mmss(song['duration']),
            total_plays=song['metadata']['total_plays'],
            total_elapsed_ms=song['metadata']['total_elapsed_ms']
        )
        store.append(song_obj)
    return songs


def _rounded_art_cache_path(filename: str, size: int, radius: int, shadow: bool) -> str:
    """Builds the cache file path for a rounded version of the given image."""
    key = f"{filename}|{size}|{radius}|{shadow}"
    digest = hashlib.sha1(key.encode()).hexdigest()
    return os.path.join(ROUNDED_ART_CACHE_DIR, f"{digest}.png")


def __round_image(filename, size, radius=15, shadow=True):
    """Round image corners using Cairo, reusing a cached rendering from
    disk when the source file hasn't changed since it was cached."""
    cache_path = _rounded_art_cache_path(filename, size, radius, shadow)
    if (os.path.exists(cache_path) and
            os.path.getmtime(cache_path) >= os.path.getmtime(filename)):
        try:
            return Gdk.Texture.new_from_filename(cache_path)
        except GLib.Error:
            pass  # cache file is corrupt/unreadable

    # load image
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
        filename=filename,
        width=size,
        height=size,
        preserve_aspect_ratio=True
    )
    width = pixbuf.get_width()
    height = pixbuf.get_height()

    # shadow config
    shadow_offset = 1
    shadow_blur = 3

    if shadow:
        canvas_width = width + shadow_blur
        canvas_height = height + shadow_blur
    else:
        canvas_width = width
        canvas_height = height

    # setup cairo
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, canvas_width, canvas_height)
    ctx = cairo.Context(surface)

    # draw shadow
    if shadow:
        ctx.new_sub_path()
        ctx.arc(width - radius + shadow_offset, radius + shadow_offset, radius, -math.pi/2, 0)
        ctx.arc(width - radius + shadow_offset, height - radius + shadow_offset, radius, 0, math.pi/2)
        ctx.arc(radius + shadow_offset, height - radius + shadow_offset, radius, math.pi/2, math.pi)
        ctx.arc(radius + shadow_offset, radius + shadow_offset, radius, math.pi, 3*math.pi/2)
        ctx.close_path()
        ctx.set_source_rgba(0, 0, 0, 0.15)
        ctx.fill()

    # draw rounded rectangle
    ctx.new_sub_path()
    ctx.arc(width - radius, radius, radius, -math.pi/2, 0)
    ctx.arc(width - radius, height - radius, radius, 0, math.pi/2)
    ctx.arc(radius, height - radius, radius, math.pi/2, math.pi)
    ctx.arc(radius, radius, radius, math.pi, 3*math.pi/2)
    ctx.close_path()
    ctx.clip()

    # draw pixbuf
    Gdk.cairo_set_source_pixbuf(ctx, pixbuf, 0, 0)
    ctx.paint()

    # convert to texture
    rounded_pixbuf = Gdk.pixbuf_get_from_surface(surface, 0, 0, canvas_width, canvas_height)
    texture = Gdk.Texture.new_for_pixbuf(rounded_pixbuf)

    # cache to disk for future launches
    os.makedirs(ROUNDED_ART_CACHE_DIR, exist_ok=True)
    rounded_pixbuf.savev(cache_path, "png", [], [])

    return texture
