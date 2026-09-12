import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, GLib, Adw

from frontend.constants import SONG_INFO_IMAGE_MIN_SIZE, SONG_INFO_IMAGE_MAX_SIZE, SONG_INFO_MIN_TEXT_WIDTH
from .responsive_square import SquareBox, ImageTextRow

def display_media_info(info: dict, scope: str = 'song', window=None) -> Gtk.Widget:
    """Displays cover art and info for a song or an album.

    Args:
        info (dict): title/artist/album/duration/metadata to display -
            metadata's total_plays/total_elapsed_ms should already be
            at whichever scope is being shown (e.g. album-wide totals
            when scope='album')
        scope (str): 'song' or 'album' - only affects the stats wording
        window (Gtk.Window): Parent window for dialogs

    Returns:
        Gtk.Widget: The row with the display
    """
    # setup
    title, artist, album, duration, metadata = info.values()
    genres, art_path, total_elapsed_ms, total_plays = metadata.values()
    total_mins = total_elapsed_ms // 60000

    # left side: cover image
    picture = Gtk.Picture.new_for_filename(art_path)
    picture.set_content_fit(Gtk.ContentFit.CONTAIN)
    image = SquareBox(SONG_INFO_IMAGE_MIN_SIZE, SONG_INFO_IMAGE_MAX_SIZE, picture)
    image.add_css_class('song-page-image')

    # right side: text
    text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    text_box.set_valign(Gtk.Align.CENTER)

    header_box = ImageTextRow(
        SONG_INFO_IMAGE_MIN_SIZE, SONG_INFO_IMAGE_MAX_SIZE, 12, SONG_INFO_MIN_TEXT_WIDTH,
        image, text_box
    )
    header_box.add_css_class('song-header-box')

    # title, album, artist
    items = {
        'title': GLib.markup_escape_text(title),
        'album': GLib.markup_escape_text(album),
        'artist': GLib.markup_escape_text(artist),
    }
    for name, val in items.items():
        label = Gtk.Label()
        label.set_use_markup(True)
        label.set_markup(val)
        label.set_halign(Gtk.Align.START)
        label.set_ellipsize(3)
        label.set_hexpand(True)
        label.set_tooltip_markup(val)
        label.add_css_class(f'song-page-{name}-label')
        text_box.append(label)

    # genres row: label + edit button
    genres_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    genres_row.set_halign(Gtk.Align.START)

    genres_markup = f"<b>Genres:</b> <i>{GLib.markup_escape_text(genres)}</i>"
    genres_label = Gtk.Label()
    genres_label.set_use_markup(True)
    genres_label.set_markup(genres_markup)
    genres_label.set_halign(Gtk.Align.START)
    genres_label.set_ellipsize(3)
    genres_label.set_hexpand(True)
    genres_label.set_tooltip_markup(genres_markup)
    genres_label.add_css_class('song-page-genres-label')
    genres_row.append(genres_label)

    edit_btn = Gtk.Button()
    edit_btn.set_icon_name('document-edit-symbolic')
    edit_btn.set_valign(Gtk.Align.CENTER)
    edit_btn.set_tooltip_text('Edit genres')
    edit_btn.add_css_class('flat')
    edit_btn.add_css_class('edit-genres-btn')
    edit_btn.connect('clicked', lambda btn: _open_edit_genres_dialog(window, info))
    genres_row.append(edit_btn)

    text_box.append(genres_row)

    # stats
    mins_text = f"{total_mins:,} {'min' if total_mins == 1 else 'mins'}"
    times_text = "time" if total_plays == 1 else "times"
    subject = "songs from this album" if scope == 'album' else "this song"
    stats_text = f"<b>Info:</b> You've played {subject} <b>{total_plays}</b> {times_text}, for a total of <b>{mins_text}</b>"
    stats_label = Gtk.Label()
    stats_label.set_use_markup(True)
    stats_label.set_markup(stats_text)
    stats_label.set_halign(Gtk.Align.START)
    stats_label.set_ellipsize(3)
    stats_label.set_hexpand(True)
    stats_label.add_css_class('song-page-stats-label')
    text_box.append(stats_label)

    return header_box

def _open_edit_genres_dialog(window, info: dict) -> None:
    """Opens a dialog for editing a song's genres"""
    dialog = Adw.Dialog()
    dialog.set_title('Edit Genres')
    dialog.set_content_width(400)
    dialog.set_content_height(300)

    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    content.set_margin_top(20)
    content.set_margin_bottom(20)
    content.set_margin_start(20)
    content.set_margin_end(20)

    # TODO: fill out dialog content

    dialog.set_child(content)
    dialog.present(window)
