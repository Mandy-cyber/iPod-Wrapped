import os
import json
import calendar as cal
from typing import List, Union
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version("GtkSource", "5")
gi.require_version('Pango', '1.0')
from gi.repository import Gtk, GtkSource, Adw, Pango, GLib

from backend.helpers import find_top_genres, find_top_artists, find_top_albums, find_top_songs, load_stats_from_db, get_total_listening_time

class StatsFilters:
    """Represents a set of stats filters/entries to
    apply when running iPod Wrapped"""

    DEFAULT_MAX = 5

    def __init__(self) -> None:
        """Initialize default filters"""
        self.filters = {
            'mode': 'nerd',
            'start_date': None,
            'end_date': None,
            'wrapped_title': '',
            'max_artists': self.DEFAULT_MAX,
            'max_albums': self.DEFAULT_MAX,
            'max_songs': self.DEFAULT_MAX,
            'max_genres': self.DEFAULT_MAX,
        }
        self.stat_filter_box = None

    def _create_metadata_filter_box(self) -> Gtk.Box:
        """Creates the 'Mode', 'Date Range', and 'Title' filter boxes.

        Returns:
            Gtk.Box: A box with all the filter boxes/entry forms
        """
        # setup
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.add_css_class('stats-filter-box')

        # mode
        mode_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        mode_box.add_css_class('stats-mode-box')
        mode_label = Gtk.Label(label="Mode:")
        mode_label.set_xalign(0.0)
        mode_label.add_css_class('stats-filter-label')
        mode_entry = Gtk.DropDown.new_from_strings(['nerd'])
        mode_entry.add_css_class('stats-mode-dropdown')
        mode_entry.connect("notify::selected-item", self._on_mode_dropdown_changed)
        mode_box.append(mode_label)
        mode_box.append(mode_entry)

        box.append(mode_box)

        # date range
        dates_container = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        dates_container.add_css_class('stats-dates-container')
        date_label = Gtk.Label(label="Date Range:")
        date_label.set_xalign(0.0)
        date_label.add_css_class('stats-filter-label')
        dates_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        dates_box.add_css_class('stats-date-box')

        # from/start
        from_date_button = Gtk.MenuButton()
        from_date_button.set_label("Start Date")
        from_date_button.add_css_class('stats-date-button')
        from_date_button.add_css_class('stats-from-date-button')

        from_calendar = Gtk.Calendar()
        from_calendar.add_css_class('stats-calendar')
        from_popover = Gtk.Popover()
        from_popover.set_child(from_calendar)
        from_date_button.set_popover(from_popover)
        from_calendar.connect('day-selected', self._on_from_date_selected, from_date_button, from_popover)
        self._sync_calendar_on_day_click(from_calendar, self._on_from_date_selected, from_date_button, from_popover)

        dates_box.append(from_date_button)

        # to/end
        to_date_button = Gtk.MenuButton()
        to_date_button.set_label("End Date")
        to_date_button.add_css_class('stats-date-button')
        to_date_button.add_css_class('stats-to-date-button')

        to_calendar = Gtk.Calendar()
        to_calendar.add_css_class('stats-calendar')
        to_popover = Gtk.Popover()
        to_popover.set_child(to_calendar)
        to_date_button.set_popover(to_popover)
        to_calendar.connect('day-selected', self._on_to_date_selected, to_date_button, to_popover)
        self._sync_calendar_on_day_click(to_calendar, self._on_to_date_selected, to_date_button, to_popover)

        dates_box.append(to_date_button)

        # clear button
        clear_dates_button = Gtk.Button()
        clear_dates_button.set_icon_name('user-trash-symbolic')
        clear_dates_button.set_tooltip_text('Clear date range')
        clear_dates_button.add_css_class('stats-clear-dates-button')
        clear_dates_button.connect(
            'clicked', self._on_clear_dates_clicked, from_date_button, to_date_button
        )
        dates_box.append(clear_dates_button)

        dates_container.append(date_label)
        dates_container.append(dates_box)
        box.append(dates_container)

        # title
        title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        title_box.add_css_class('stats-title-box')
        title_label = Gtk.Label(label="Title:")
        title_label.set_xalign(0.0)
        title_label.add_css_class('stats-filter-label')
        title_entry = Gtk.Entry()
        title_entry.set_placeholder_text('"My 2025 iPod Wrapped"!')
        title_entry.add_css_class('stats-title-entry')
        title_entry.connect('changed', self._on_title_entry_changed)
        title_box.append(title_label)
        title_box.append(title_entry)

        box.append(title_box)

        return box

    def _create_stat_filter_box(self) -> Gtk.Box:
        """Creates the Top 'x' filter boxes.

        Returns:
            Gtk.Box: A box with all the filter boxes
        """
        # setup box
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.add_css_class('stats-stat-filter-box')

        # title
        title = Gtk.Label()
        title.set_label("Choose Your Stats")
        title.set_xalign(0.0)
        title.add_css_class('stats-filter-box-title')
        box.append(title)

        # subtitle
        # subtitle = Gtk.Label(label="N.B. In visual mode, can only select 2 stats")
        # subtitle.set_xalign(0.0)
        # subtitle.add_css_class('stats-filter-box-subtitle')
        # box.append(subtitle)

        # stat boxes
        stats = ['artists', 'albums', 'songs', 'genres']
        for stat in stats:
            stat_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
            stat_box.add_css_class('stats-indiv-stat-box')

            bullet = Gtk.Label(label="\u2022")
            bullet.add_css_class('stats-bullet')
            adjustment = Gtk.Adjustment(value=self.DEFAULT_MAX, lower=0, upper=100, step_increment=1, page_increment=10)
            stat_entry = Gtk.SpinButton(adjustment=adjustment, digits=0, numeric=True)
            stat_entry.set_value(self.DEFAULT_MAX)
            stat_label = Gtk.Label()
            stat_label.set_use_markup(True)
            stat_label.set_markup(f"Top <u>{int(self.DEFAULT_MAX)}</u> {stat}")

            stat_entry.connect('value-changed', self._on_stat_entry_changed, stat_label, stat)

            stat_box.append(bullet)
            stat_box.append(stat_entry)
            stat_box.append(stat_label)
            box.append(stat_box)

        return box

    def _on_mode_dropdown_changed(self, dropdown: Gtk.DropDown, _pspec) -> None:
        # update filter
        selected = dropdown.get_selected()
        if selected == 0:
            self.filters["mode"] = "nerd"
            if self.stat_filter_box:
                self.stat_filter_box.set_sensitive(True)

    def _on_title_entry_changed(self, entry: Gtk.Entry) -> None:
        self.filters["wrapped_title"] = entry.get_text()

    def _on_clear_dates_clicked(
        self,
        button: Gtk.Button,
        from_date_button: Gtk.MenuButton,
        to_date_button: Gtk.MenuButton
    ) -> None:
        self.filters['start_date'] = None
        self.filters['end_date'] = None
        from_date_button.set_label("Start Date")
        to_date_button.set_label("End Date")

    def _on_stat_entry_changed(self, spin_button: Gtk.SpinButton, label: Gtk.Label, stat: str) -> None:
        # update label
        value = int(spin_button.get_value())
        stat_text = stat[:-1] if value == 1 else stat
        label.set_markup(f"Top <u>{value}</u> {stat_text}")
        # update stat
        self.filters[f"max_{stat}"] = value

    def _glib_date_to_unix(self, glib_date, end_of_day: bool = False) -> int:
        """Convert a GLib.DateTime from Gtk.Calendar to a unix timestamp (int)"""
        import datetime
        year = glib_date.get_year()
        month = glib_date.get_month()
        day = glib_date.get_day_of_month()
        if end_of_day:
            dt = datetime.datetime(year, month, day, 23, 59, 59)
        else:
            dt = datetime.datetime(year, month, day, 0, 0, 0)
        return int(dt.timestamp())

    def _sync_calendar_on_day_click(self, calendar: Gtk.Calendar, callback, button: Gtk.MenuButton, popover: Gtk.Popover) -> None:
        """Ensures clicking any day in the calendar applies it, even the
        already-selected day.
        """
        day_grid = None
        child = calendar.get_first_child()
        while child:
            if isinstance(child, Gtk.Grid):
                day_grid = child
                break
            child = child.get_next_sibling()

        if day_grid is None:
            return

        def on_released(gesture, n_press, x, y):
            picked = day_grid.pick(x, y, Gtk.PickFlags.DEFAULT)
            if picked is not None and picked.has_css_class('day-number'):
                GLib.idle_add(lambda: (callback(calendar, button, popover), False)[1])

        gesture = Gtk.GestureClick()
        gesture.connect('released', on_released)
        day_grid.add_controller(gesture)

    def _on_from_date_selected(self, calendar: Gtk.Calendar, button: Gtk.MenuButton, popover: Gtk.Popover) -> None:
        # update label
        date = calendar.get_date()
        button.set_label(f"{date.get_year()}-{date.get_month():02d}-{date.get_day_of_month():02d}")
        # update stat
        self.filters['start_date'] = date
        popover.popdown()

    def _on_to_date_selected(self, calendar: Gtk.Calendar, button: Gtk.MenuButton, popover: Gtk.Popover) -> None:
        # update label
        date = calendar.get_date()
        button.set_label(f"{date.get_year()}-{date.get_month():02d}-{date.get_day_of_month():02d}")
        # update stat
        self.filters['end_date'] = date
        popover.popdown()

    def _clear_pane(self, pane: Gtk.Box) -> None:
        """Clears the given pane of any widgets/elements"""
        while True:
            child = pane.get_first_child()
            if not child:
                break
            pane.remove(child)

    def _hide_album_art_field(self, results: Union[dict, list]) -> Union[dict, list]:
        """Removes all occurrences of the 'album_art' field from
        the given results. This field is really only used on
        the backend and is not for viewing."""
        if isinstance(results, dict):
            new_dict = {}
            for key, value in results.items():
                if key != 'album_art':
                    new_dict[key] = self._hide_album_art_field(value)
            return new_dict
        elif isinstance(results, list):
            return [self._hide_album_art_field(item) for item in results]
        else:
            return results

    def _nerd_mode_stats_view(self, results: dict) -> GtkSource.View:
        """Creates a JSON code block view of the given results"""
        # setup lang + syntax
        source_manager = GtkSource.LanguageManager.get_default()
        json_lang = source_manager.get_language("json")
        buffer = GtkSource.Buffer()
        if json_lang:
            buffer.set_language(json_lang)
            buffer.set_highlight_syntax(True)

        # add code
        cleaned_results = self._hide_album_art_field(results)
        text = json.dumps(cleaned_results, indent=4, ensure_ascii=False)
        buffer.set_text(text, len(text))

        # set light mode
        scheme_manager = GtkSource.StyleSchemeManager.get_default()
        dark_mode = scheme_manager.get_scheme("solarized-light")
        if dark_mode:
            buffer.set_style_scheme(dark_mode)

        # finish code block setup
        source_view = GtkSource.View(buffer=buffer)
        source_view.set_show_line_numbers(True)
        source_view.set_editable(False)
        source_view.set_wrap_mode(Gtk.WrapMode.WORD)
        source_view.add_css_class('nerd-mode-json-view')
        return source_view

    def _show_stats(self, stats_pane: Gtk.Box) -> None:
        """Calculates stats based on self.filters and displays them
        in the given pane."""
        # setup
        results = {'metadata': {}, 'data': {}}
        for k, v in self.filters.items():
            if k == 'start_date' or k == 'end_date':
                # convert dates to str
                if v:
                    results['metadata'][k] = f"{v.get_year()}-{v.get_month():02d}-{v.get_day_of_month():02d}"
                else:
                    results['metadata'][k] = None
            else:
                results['metadata'][k] = v

        categories = {
            'artists': find_top_artists,
            'albums': find_top_albums,
            'songs': find_top_songs,
            'genres': find_top_genres
        }

        # convert GLib dates to unix timestamps
        start_date = None
        end_date = None
        if self.filters['start_date']:
            start_date = self._glib_date_to_unix(self.filters['start_date'])
        if self.filters['end_date']:
            end_date = self._glib_date_to_unix(self.filters['end_date'], end_of_day=True)

        # load data for making stats
        db_stats = load_stats_from_db(
            start_date=start_date,
            end_date=end_date
        )

        # breakdown by category
        for category, cat_func in categories.items():
            top = cat_func(
                n=self.filters[f'max_{category}'],
                stats_data=db_stats
            )
            results['data'][f'top_{category}'] = top

        # total listening time
        results['data']['total_listened_mins'] = get_total_listening_time(
            stats_data=db_stats,
            start_date=start_date,
            end_date=end_date
        )

        # clear
        mode = self.filters['mode']
        self._clear_pane(stats_pane)

        if mode == 'nerd':
            # nerd mode -- json
            source_view = self._nerd_mode_stats_view(results)
            stats_pane.append(source_view)

    def create_wrapped_box(self, stats_pane: Gtk.Box) -> Gtk.Box:
        """Creates a box with all the Wrapped page filters
        and displays the search results in the given stats pane"""
        # setup
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.add_css_class('stats-pg-filters')

        # add sub-boxes
        metadata_box = self._create_metadata_filter_box()
        self.stat_filter_box = self._create_stat_filter_box()
        box.append(metadata_box)
        box.append(self.stat_filter_box)

        # button
        generate_btn = Gtk.Button()
        generate_btn.set_label("Generate")
        generate_btn.set_size_request(60, 30)
        generate_btn.add_css_class('stats-pg-generate-btn')
        generate_btn.connect("clicked", lambda btn: self._show_stats(stats_pane))

        box.append(generate_btn)

        return box
