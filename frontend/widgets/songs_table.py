from typing import Optional
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gio, GObject


class Song(GObject.Object):
    """Represents a song in the table """
    __gtype_name__ = 'Song'

    title = GObject.Property(type=str, default='')
    artist = GObject.Property(type=str, default='')
    album = GObject.Property(type=str, default='')
    duration = GObject.Property(type=str, default='')
    total_plays = GObject.Property(type=int, default=0)
    total_elapsed_ms = GObject.Property(type=int, default=0)

    def __init__(
        self, title: Optional[str] = None, artist: Optional[str] = None,
        album: Optional[str] = None, duration: Optional[str] = None,
        total_plays: int = 0, total_elapsed_ms: int = 0
        ) -> None:
        """Initialize with song data"""
        super().__init__()
        self.title = title if title is not None else ''
        self.artist = artist if artist is not None else ''
        self.album = album if album is not None else ''
        self.duration = duration if duration is not None else ''
        self.total_plays = total_plays
        self.total_elapsed_ms = total_elapsed_ms

def create_song_store() -> Gio.ListStore:
    """Creates a list store for songs."""
    return Gio.ListStore(item_type=Song)

def create_song_selection_model(store: Gio.ListStore) -> tuple[Gtk.SingleSelection, Gtk.SortListModel]:
    """Wraps the given store in a sort model and single selection model.

    Returns:
        tuple: (selection_model, sort_model)
    """
    sort_model = Gtk.SortListModel(model=store)
    selection_model = Gtk.SingleSelection(model=sort_model, can_unselect=True)
    return selection_model, sort_model

def _setup_text_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    """Setup callback columns (title/artist/album)."""
    label = Gtk.Label(xalign=0)
    label.set_ellipsize(3)
    label.add_css_class('songs-table-cell')
    list_item.set_child(label)

def _bind_title_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    song_obj = list_item.get_item()
    label = list_item.get_child()
    if isinstance(song_obj, Song) and isinstance(label, Gtk.Label):
        label.set_label(song_obj.title)

def _bind_artist_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    song_obj = list_item.get_item()
    label = list_item.get_child()
    if isinstance(song_obj, Song) and isinstance(label, Gtk.Label):
        label.set_label(song_obj.artist)

def _bind_album_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    song_obj = list_item.get_item()
    label = list_item.get_child()
    if isinstance(song_obj, Song) and isinstance(label, Gtk.Label):
        label.set_label(song_obj.album)

def _setup_duration_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    duration_label = Gtk.Label(xalign=1)
    duration_label.add_css_class('songs-table-cell')
    list_item.set_child(duration_label)

def _bind_duration_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    song_obj = list_item.get_item()
    duration_label = list_item.get_child()
    if isinstance(song_obj, Song) and isinstance(duration_label, Gtk.Label):
        duration_label.set_label(song_obj.duration)

def _setup_plays_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    plays_label = Gtk.Label(xalign=1)
    plays_label.add_css_class('songs-table-cell')
    list_item.set_child(plays_label)

def _bind_plays_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    song_obj = list_item.get_item()
    plays_label = list_item.get_child()
    if isinstance(song_obj, Song) and isinstance(plays_label, Gtk.Label):
        plays_label.set_label(str(song_obj.total_plays))

def _setup_time_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    time_label = Gtk.Label(xalign=1)
    time_label.add_css_class('songs-table-cell')
    list_item.set_child(time_label)

def _bind_time_column(factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
    song_obj = list_item.get_item()
    time_label = list_item.get_child()
    if isinstance(song_obj, Song) and isinstance(time_label, Gtk.Label):
        time_label.set_label(f"{song_obj.total_elapsed_ms // 60000:,}")

def _create_column_sorter(column: Gtk.ColumnViewColumn, prop_name: str) -> None:
    """Creates a sorter for the given column"""
    prop_exp = Gtk.PropertyExpression.new(Song, None, prop_name)

    property_type = Song.find_property(prop_name).value_type.fundamental  # type: ignore
    if property_type == GObject.TYPE_STRING:
        sorter = Gtk.StringSorter.new(prop_exp)
    elif property_type == GObject.TYPE_INT:
        sorter = Gtk.NumericSorter.new(prop_exp)
    else:
        raise ValueError(f"no sorter defined for property type {property_type}")

    column.set_sorter(sorter)

def create_songs_table(
    selection_model: Gtk.SelectionModel, sort_model: Gtk.SortListModel,
    scroll_to_top_callback=None, show_columns: Optional[dict] = None
) -> tuple[Gtk.ColumnView, dict]:
    """Creates the ColumnView (i.e. songs table).

    Returns:
        tuple: (column_view, columns) where columns maps each Song property
            name (e.g. 'title', 'total_plays') to its Gtk.ColumnViewColumn,
            for callers that want to trigger sorting programmatically via
            column_view.sort_by_column(columns['title'], ...)
    """
    column_view = Gtk.ColumnView(model=selection_model)
    column_view.set_show_row_separators(True)
    column_view.set_show_column_separators(False)
    column_view.add_css_class('songs-table')
    columns: dict = {}

    if show_columns is None:
        show_columns = {
            'title': True, 'artist': True, 'album': True,
            'duration': True, 'plays': True, 'time': True,
        }

    # title column
    if show_columns.get('title', True):
        title_factory = Gtk.SignalListItemFactory()
        title_factory.connect("setup", _setup_text_column)
        title_factory.connect("bind", _bind_title_column)
        title_column = Gtk.ColumnViewColumn(title="Title", factory=title_factory)
        title_column.set_resizable(True)
        title_column.set_expand(True)
        _create_column_sorter(title_column, 'title')
        column_view.append_column(title_column)
        columns['title'] = title_column

    # artist column
    if show_columns.get('artist', True):
        artist_factory = Gtk.SignalListItemFactory()
        artist_factory.connect("setup", _setup_text_column)
        artist_factory.connect("bind", _bind_artist_column)
        artist_column = Gtk.ColumnViewColumn(title="Artist", factory=artist_factory)
        artist_column.set_resizable(True)
        artist_column.set_expand(True)
        _create_column_sorter(artist_column, 'artist')
        column_view.append_column(artist_column)
        columns['artist'] = artist_column

    # album column
    if show_columns.get('album', True):
        album_factory = Gtk.SignalListItemFactory()
        album_factory.connect("setup", _setup_text_column)
        album_factory.connect("bind", _bind_album_column)
        album_column = Gtk.ColumnViewColumn(title="Album", factory=album_factory)
        album_column.set_resizable(True)
        album_column.set_expand(True)
        _create_column_sorter(album_column, 'album')
        column_view.append_column(album_column)
        columns['album'] = album_column

    # duration column
    if show_columns.get('duration', True):
        duration_factory = Gtk.SignalListItemFactory()
        duration_factory.connect("setup", _setup_duration_column)
        duration_factory.connect("bind", _bind_duration_column)
        duration_column = Gtk.ColumnViewColumn(title="Duration", factory=duration_factory)
        duration_column.set_resizable(True)
        _create_column_sorter(duration_column, 'duration')
        column_view.append_column(duration_column)
        columns['duration'] = duration_column

    # play count column
    plays_factory = Gtk.SignalListItemFactory()
    plays_factory.connect("setup", _setup_plays_column)
    plays_factory.connect("bind", _bind_plays_column)
    plays_column = Gtk.ColumnViewColumn(title="Total Plays", factory=plays_factory)
    plays_column.set_resizable(True)
    plays_column.set_visible(show_columns.get('plays', True))
    _create_column_sorter(plays_column, 'total_plays')
    column_view.append_column(plays_column)
    columns['total_plays'] = plays_column

    # total listening time column
    time_factory = Gtk.SignalListItemFactory()
    time_factory.connect("setup", _setup_time_column)
    time_factory.connect("bind", _bind_time_column)
    time_column = Gtk.ColumnViewColumn(title="Listening Time (mins)", factory=time_factory)
    time_column.set_resizable(True)
    time_column.set_visible(show_columns.get('time', True))
    _create_column_sorter(time_column, 'total_elapsed_ms')
    column_view.append_column(time_column)
    columns['total_elapsed_ms'] = time_column

    sort_model.set_sorter(column_view.get_sorter())

    if scroll_to_top_callback:
        sort_model.connect('items-changed', lambda *args: scroll_to_top_callback())

    return column_view, columns
