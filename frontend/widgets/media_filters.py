import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk
from typing import Callable, List

from frontend.constants import SORT_OPTIONS

class MediaFiltersLayout(Gtk.LayoutManager):
    """Shows the inline row when it fits in the given width, otherwise
    collapses to a single button (MediaFilters.set_collapsed)."""

    def do_measure(self, widget, orientation, for_size):
        btn_min, btn_nat, _, _ = widget.collapsed_btn.measure(orientation, for_size)
        if orientation == Gtk.Orientation.HORIZONTAL:
            # check row state/measurement
            natural = widget.get_natural_width()
            return (btn_min, max(natural, btn_min), -1, -1)
        row_min, row_nat, _, _ = widget.row.measure(orientation, for_size)
        return (max(row_min, btn_min), max(row_nat, btn_nat), -1, -1)

    def do_allocate(self, widget, width, height, baseline):
        widget.set_collapsed(widget.get_natural_width() > width)
        if widget._collapsed:
            _, nat_w, _, _ = widget.collapsed_btn.measure(Gtk.Orientation.HORIZONTAL, -1)
            widget.collapsed_btn.allocate(min(nat_w, width), height, baseline, None)
        else:
            widget.row.allocate(width, height, baseline, None)


class MediaFilters(Gtk.Widget):
    """Reusable search/filter/sort toolbar shared by the Albums and Songs pages."""

    __gtype_name__ = 'MediaFilters'

    ALL_OPTION = 'All'

    def __init__(
        self,
        mode: str,
        genre_options: List[str],
        artist_options: List[str],
        on_change: Callable[[dict], None],
        show_missing_data_toggle: bool = False
    ) -> None:
        """Initialize the toolbar.

        Args:
            mode: 'albums' or 'songs'
            genre_options: distinct genres currently in the library
            artist_options: distinct artists currently in the library
            on_change: called with self.filters whenever any control changes
            show_missing_data_toggle: whether to show the "missing data" toggle
        """
        super().__init__()
        self.set_layout_manager(MediaFiltersLayout())
        self.add_css_class('media-filters')

        self.on_change = on_change
        self._suppress_change = False
        self._collapsed = False
        self.filters = {
            'search': '',
            'genre': None,
            'artist': None,
            'sort': 'default',
            'missing_data_only': False,
        }

        # inline row - holds every control when expanded
        self.row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.row.set_halign(Gtk.Align.START)
        self.row.set_parent(self)

        # collapsed row - a single button that opens a popup
        self.popover_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.popover_box.add_css_class('media-filters-popover-box')
        self.popover_box.set_size_request(200, -1)
        popover = Gtk.Popover()
        popover.set_child(self.popover_box)
        self.collapsed_btn = Gtk.MenuButton()
        self.collapsed_btn.set_icon_name('view-filter-symbolic')
        self.collapsed_btn.set_tooltip_text('Search & filter')
        self.collapsed_btn.set_popover(popover)
        self.collapsed_btn.set_visible(False)
        self.collapsed_btn.set_parent(self)

        # search entry
        self.search_entry = Gtk.SearchEntry()
        placeholder = "Search albums or artists..." if mode == 'albums' else "Search songs or artists..."
        self.search_entry.set_placeholder_text(placeholder)
        self.search_entry.set_halign(Gtk.Align.START)
        self.search_entry.add_css_class('media-filters-search')
        self.search_entry.connect('search-changed', self._on_search_changed)
        self.row.append(self.search_entry)

        # genre dropdown
        genre_model = Gtk.StringList.new([self.ALL_OPTION] + sorted(genre_options))
        self.genre_dropdown = Gtk.DropDown(model=genre_model)
        self.genre_dropdown.set_enable_search(True)
        self.genre_dropdown.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, 'string'))
        self.genre_dropdown.add_css_class('media-filters-dropdown')
        self.genre_dropdown.connect('notify::selected-item', self._on_genre_changed)
        self.row.append(self._labeled('Genre:', self.genre_dropdown))

        # artist dropdown
        artist_model = Gtk.StringList.new([self.ALL_OPTION] + sorted(artist_options))
        self.artist_dropdown = Gtk.DropDown(model=artist_model)
        self.artist_dropdown.set_enable_search(True)
        self.artist_dropdown.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, 'string'))
        self.artist_dropdown.add_css_class('media-filters-dropdown')
        self.artist_dropdown.connect('notify::selected-item', self._on_artist_changed)
        self.row.append(self._labeled('Artist:', self.artist_dropdown))

        # sort dropdown
        sort_model = Gtk.StringList.new([label for _, label in SORT_OPTIONS])
        self.sort_dropdown = Gtk.DropDown(model=sort_model)
        self.sort_dropdown.add_css_class('media-filters-dropdown')
        self.sort_dropdown.connect('notify::selected-item', self._on_sort_changed)
        self.row.append(self._labeled('Sort:', self.sort_dropdown))

        # missing data toggle (albums only)
        self.missing_data_toggle = None
        if show_missing_data_toggle:
            self.missing_data_toggle = Gtk.ToggleButton(label="Missing data")
            self.missing_data_toggle.set_tooltip_text("Show only albums missing genres or cover art")
            self.missing_data_toggle.set_halign(Gtk.Align.START)
            self.missing_data_toggle.add_css_class('media-filters-toggle')
            self.missing_data_toggle.connect('toggled', self._on_missing_data_toggled)
            self.row.append(self.missing_data_toggle)

        # clear all filters/sorts
        self.clear_btn = Gtk.Button()
        self.clear_btn.set_child(Gtk.Image.new_from_icon_name('edit-clear-all-symbolic'))
        self.clear_btn.set_tooltip_text('Clear all filters')
        self.clear_btn.set_halign(Gtk.Align.START)
        self.clear_btn.add_css_class('media-filters-clear-btn')
        self.clear_btn.connect('clicked', self._on_clear_clicked)
        self.row.append(self.clear_btn)

        # all controls for switching between row/popover_box
        self._controls = [self.search_entry]
        for dropdown in (self.genre_dropdown, self.artist_dropdown, self.sort_dropdown):
            self._controls.append(dropdown.get_parent())
        if self.missing_data_toggle is not None:
            self._controls.append(self.missing_data_toggle)
        self._controls.append(self.clear_btn)

    def get_natural_width(self) -> int:
        """Returns the natural width needed to show every control inline"""
        total = 0
        for i, control in enumerate(self._controls):
            _, natural, _, _ = control.measure(Gtk.Orientation.HORIZONTAL, -1)
            total += natural
            if i > 0:
                total += self.row.get_spacing()
        return total

    def set_collapsed(self, collapsed: bool) -> None:
        """Switches between the inline row and the collapsed popover button."""
        if collapsed == self._collapsed:
            return
        self._collapsed = collapsed

        source = self.row if collapsed else self.popover_box
        dest = self.popover_box if collapsed else self.row
        for control in self._controls:
            source.remove(control)
            dest.append(control)
            control.set_halign(Gtk.Align.FILL if collapsed else Gtk.Align.START)

        if collapsed:
            clear_label = Gtk.Label()
            clear_label.set_markup('<u>Clear filters</u>')
            self.clear_btn.set_child(clear_label)
        else:
            self.clear_btn.set_child(Gtk.Image.new_from_icon_name('edit-clear-all-symbolic'))

        self.row.set_visible(not collapsed)
        self.collapsed_btn.set_visible(collapsed)

    def do_dispose(self) -> None:
        child = self.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            child.unparent()
            child = next_child
        Gtk.Widget.do_dispose(self)

    def _labeled(self, text: str, control: Gtk.Widget) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        box.set_halign(Gtk.Align.START)
        control.set_hexpand(True)
        label = Gtk.Label(label=text)
        label.add_css_class('media-filters-label')
        box.append(label)
        box.append(control)
        return box

    def set_missing_data_only(self, active: bool) -> None:
        """Programmatically sets the missing-data toggle (e.g. from a notice's action button)."""
        if self.missing_data_toggle is not None:
            self.missing_data_toggle.set_active(active)

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        if self._suppress_change:
            return
        self.filters['search'] = entry.get_text().strip().lower()
        self.on_change(self.filters)

    def _on_genre_changed(self, dropdown: Gtk.DropDown, _pspec) -> None:
        if self._suppress_change:
            return
        selected = dropdown.get_selected_item()
        value = selected.get_string() if selected else None
        self.filters['genre'] = None if value == self.ALL_OPTION else value
        self.on_change(self.filters)

    def _on_artist_changed(self, dropdown: Gtk.DropDown, _pspec) -> None:
        if self._suppress_change:
            return
        selected = dropdown.get_selected_item()
        value = selected.get_string() if selected else None
        self.filters['artist'] = None if value == self.ALL_OPTION else value
        self.on_change(self.filters)

    def _on_sort_changed(self, dropdown: Gtk.DropDown, _pspec) -> None:
        if self._suppress_change:
            return
        pos = dropdown.get_selected()
        if pos == Gtk.INVALID_LIST_POSITION or pos >= len(SORT_OPTIONS):
            return
        self.filters['sort'] = SORT_OPTIONS[pos][0]
        self.on_change(self.filters)

    def _on_missing_data_toggled(self, toggle: Gtk.ToggleButton) -> None:
        if self._suppress_change:
            return
        self.filters['missing_data_only'] = toggle.get_active()
        self.on_change(self.filters)

    def _on_clear_clicked(self, btn: Gtk.Button) -> None:
        """Resets every control back to its default and applies once."""
        self._suppress_change = True
        self.search_entry.set_text('')
        self.genre_dropdown.set_selected(0)
        self.artist_dropdown.set_selected(0)
        self.sort_dropdown.set_selected(0)
        if self.missing_data_toggle is not None:
            self.missing_data_toggle.set_active(False)
        self._suppress_change = False

        self.filters = {
            'search': '',
            'genre': None,
            'artist': None,
            'sort': 'default',
            'missing_data_only': False,
        }
        self.on_change(self.filters)
