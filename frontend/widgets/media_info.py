import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, GLib, Adw

from backend.constants import ALL_GENRES
from backend.helpers import update_album_genres
from frontend.constants import SONG_INFO_IMAGE_MIN_SIZE, SONG_INFO_IMAGE_MAX_SIZE, SONG_INFO_MIN_TEXT_WIDTH
from .responsive_square import SquareBox, ImageTextRow
from .banner import show_banner

def display_media_info(info: dict, scope: str = 'song', window=None) -> Gtk.Widget:
    """Displays cover art and info for a song or an album.

    Args:
        info (dict): title/artist/album/duration/metadata to display -
            metadata's total_plays/total_elapsed_ms should already be
            at whichever scope is being shown (e.g. album-wide totals
            when scope='album')
        scope (str): 'song' or 'album' - only affects the stats wording
            and whether genres are editable (album-only)
        window (Gtk.Window): Parent window for dialogs

    Returns:
        Gtk.Widget: The row with the display
    """
    # setup
    title = info['title']
    artist = info['artist']
    album = info['album']
    metadata = info['metadata']
    genres = metadata['genres']
    art_path = metadata['art_path']
    total_elapsed_ms = metadata['total_elapsed_ms']
    total_plays = metadata['total_plays']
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

    # title, [album,] artist
    if scope == 'album':
        display_rows = [
            ('title', title, 'song-page-title-label'),
            ('artist', artist, 'song-page-album-label'),
        ]
    else:
        display_rows = [
            ('title', title, 'song-page-title-label'),
            ('album', album, 'song-page-album-label'),
            ('artist', artist, 'song-page-artist-label'),
        ]

    for _, val, css_class in display_rows:
        escaped = GLib.markup_escape_text(val)
        label = Gtk.Label()
        label.set_use_markup(True)
        label.set_markup(escaped)
        label.set_halign(Gtk.Align.START)
        label.set_ellipsize(3)
        label.set_hexpand(True)
        label.set_tooltip_markup(escaped)
        label.add_css_class(css_class)
        text_box.append(label)

    # genres row: label + edit button (album scope only)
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

    if scope == 'album':
        edit_btn = Gtk.Button()
        edit_btn.set_icon_name('document-edit-symbolic')
        edit_btn.set_valign(Gtk.Align.CENTER)
        edit_btn.set_tooltip_text('Edit genres')
        edit_btn.add_css_class('flat')
        edit_btn.add_css_class('edit-genres-btn')
        edit_btn.connect(
            'clicked',
            lambda btn: _open_edit_genres_dialog(window, album, artist, genres, genres_label)
        )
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

def _create_removable_genre_chip(genre: str, on_remove) -> Gtk.Widget:
    """Creates a small removable 'chip' widget for one genre.

    Args:
        genre (str): the genre this chip represents
        on_remove (Callable[[str], None]): called with `genre` when the
            chip's remove button is clicked

    Returns:
        Gtk.Widget: the chip widget
    """
    chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    chip.add_css_class('edit-genre-chip')

    label = Gtk.Label(label=genre)
    chip.append(label)

    remove_btn = Gtk.Button()
    remove_btn.set_icon_name('window-close-symbolic')
    remove_btn.add_css_class('flat')
    remove_btn.add_css_class('edit-genre-chip-remove')
    remove_btn.connect('clicked', lambda btn: on_remove(genre))
    chip.append(remove_btn)

    return chip

def _open_edit_genres_dialog(
    window, album: str, artist: str, current_genres: str, genres_label: Gtk.Label
) -> None:
    """Opens a dialog for editing an album's genres.

    Args:
        window: parent window
        album (str): the album whose genres are being edited
        artist (str): the album's artist
        current_genres (str): the album's current comma-separated genres
        genres_label (Gtk.Label): the on-screen label to update in place
            on a successful save
    """
    working_genres = [g.strip() for g in current_genres.split(',') if g.strip()]

    dialog = Adw.Dialog()
    dialog.set_title('Edit Genres')
    dialog.set_content_width(420)
    dialog.set_content_height(380)

    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    content.set_margin_top(16)
    content.set_margin_bottom(16)
    content.set_margin_start(16)
    content.set_margin_end(16)
    content.add_css_class('edit-genres-dialog')

    context_label = Gtk.Label()
    context_label.set_use_markup(True)
    context_label.set_markup(
        f"<b>{GLib.markup_escape_text(album)}</b> "
        f"by <b>{GLib.markup_escape_text(artist)}</b>"
    )
    context_label.set_wrap(True)
    context_label.set_halign(Gtk.Align.START)
    content.append(context_label)

    # current genres, as removable chips
    chips_box = Gtk.FlowBox()
    chips_box.set_selection_mode(Gtk.SelectionMode.NONE)
    chips_box.set_max_children_per_line(100)
    chips_box.set_row_spacing(6)
    chips_box.set_column_spacing(6)
    chips_box.set_homogeneous(False)
    chips_box.add_css_class('edit-genre-chips-box')
    content.append(chips_box)

    def refresh_chips() -> None:
        child = chips_box.get_first_child()
        while child:
            chips_box.remove(child)
            child = chips_box.get_first_child()
        for g in working_genres:
            chips_box.append(_create_removable_genre_chip(g, remove_genre))

    def remove_genre(genre: str) -> None:
        if genre in working_genres:
            working_genres.remove(genre)
            refresh_chips()

    def add_genre(genre: str) -> None:
        genre = genre.strip()
        if not genre or any(g.lower() == genre.lower() for g in working_genres):
            return
        working_genres.append(genre)
        refresh_chips()

    refresh_chips()

    # add a known genre via searchable dropdown -- adding only happens on
    # an explicit Add click, not reactively on selection change. Gtk.DropDown
    # has no "no selection" state, so picking the same genre twice in a row
    # wouldn't otherwise re-fire notify::selected-item; a nudge-based
    # workaround was tried but it visibly changed the dropdown's own
    # displayed label after every add, which read as picking the wrong item.
    dropdown_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    genre_model = Gtk.StringList.new(sorted(ALL_GENRES))
    dropdown = Gtk.DropDown(model=genre_model)
    dropdown.set_enable_search(True)
    dropdown.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, 'string'))
    dropdown.set_hexpand(True)

    def on_dropdown_add(*_args) -> None:
        selected = dropdown.get_selected_item()
        if selected is not None:
            add_genre(selected.get_string())

    dropdown_add_btn = Gtk.Button(label='Add')
    dropdown_add_btn.connect('clicked', on_dropdown_add)
    dropdown_row.append(dropdown)
    dropdown_row.append(dropdown_add_btn)
    content.append(dropdown_row)

    # add a custom genre via free text
    custom_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    custom_entry = Gtk.Entry()
    custom_entry.set_placeholder_text('Add a custom genre...')
    custom_entry.set_hexpand(True)

    def on_custom_add(*_args) -> None:
        add_genre(custom_entry.get_text())
        custom_entry.set_text('')

    custom_entry.connect('activate', on_custom_add)
    custom_add_btn = Gtk.Button(label='Add')
    custom_add_btn.connect('clicked', on_custom_add)
    custom_row.append(custom_entry)
    custom_row.append(custom_add_btn)
    content.append(custom_row)

    # save/cancel
    button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    button_box.set_halign(Gtk.Align.END)

    cancel_btn = Gtk.Button(label='Cancel')
    cancel_btn.connect('clicked', lambda btn: dialog.close())

    save_btn = Gtk.Button(label='Save')
    save_btn.add_css_class('suggested-action')

    def on_save(btn) -> None:
        joined = ','.join(working_genres)
        success = update_album_genres(album, artist, joined)
        if success:
            escaped = GLib.markup_escape_text(joined)
            updated_markup = f"<b>Genres:</b> <i>{escaped}</i>"
            genres_label.set_markup(updated_markup)
            genres_label.set_tooltip_markup(updated_markup)
            if window is not None and hasattr(window, 'refresh_all_pages'):
                window.refresh_all_pages()
            if window is not None and hasattr(window, 'success_banner'):
                show_banner(window.success_banner, 'Genres updated!')
            dialog.close()
        elif window is not None and hasattr(window, 'error_banner'):
            show_banner(window.error_banner, 'Failed to update genres')

    save_btn.connect('clicked', on_save)

    button_box.append(cancel_btn)
    button_box.append(save_btn)
    content.append(button_box)

    # toolbar view w/header
    toolbar_view = Adw.ToolbarView()
    toolbar_view.set_content(content)
    header_bar = Adw.HeaderBar()
    toolbar_view.add_top_bar(header_bar)

    dialog.set_child(toolbar_view)
    dialog.present(window)
