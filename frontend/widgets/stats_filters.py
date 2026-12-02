import re
import json
import zipfile
import io
import calendar as cal
from typing import List, Optional, Union
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version("GtkSource", "5")
gi.require_version('Pango', '1.0')
from gi.repository import Gtk, GtkSource, Adw, Pango, GLib, Gdk, Gio

from backend.helpers import find_top_genres, find_top_artists, find_top_albums, find_top_songs, load_stats_from_db, get_total_listening_time
from backend.prefs_manager import load_visual_prefs, save_visual_color
from ..constants import (
    JSON_ZOOM_MIN_PX, JSON_ZOOM_MAX_PX, JSON_ZOOM_BASE_PX, JSON_ZOOM_STEP_PX,
    VISUAL_MODE_TOP_N, VISUAL_CARD_ART_MIN, VISUAL_CARD_ART_SIZE, VISUAL_CARD_MIN_WIDTH,
    VISUAL_CARD_MIN_TEXT_WIDTH, VISUAL_DEFAULT_CATEGORY_COLORS,
    VISUAL_GRID_SPACING, VISUAL_BADGE_SIZE, STORY_WIDTH, STORY_HEIGHT,
    STORY_PREVIEW_MIN_HEIGHT, STORY_PREVIEW_MAX_HEIGHT,
)
from .banner import show_banner, hide_banner
from .rounded_art import round_image, widget_to_png, widget_to_png_bytes, texture_from_surface
from .responsive_grid import EqualGrid, StoryRow
from .responsive_square import ImageTextRow
from .story_cards import (
    resolve_entry_art, collect_art_paths, collect_collage_art_paths,
    render_category_story, render_summary_story, render_minutes_collage_story
)

class StatsFilters:
    """Represents a set of stats filters/entries to
    apply when running iPod Wrapped"""

    DEFAULT_MAX = 5

    def __init__(
        self, error_banner: Optional[Adw.Banner] = None, success_banner: Optional[Adw.Banner] = None
    ) -> None:
        """Initialize default filters"""
        self.filters = {
            'mode': 'nerd',
            'format': 'grid',
            'start_date': None,
            'end_date': None,
            'wrapped_title': '',
            'max_artists': self.DEFAULT_MAX,
            'max_albums': self.DEFAULT_MAX,
            'max_songs': self.DEFAULT_MAX,
            'max_genres': self.DEFAULT_MAX,
        }
        self.stat_filter_box = None
        self.format_row = None
        self.error_banner = error_banner
        self.success_banner = success_banner
        self._last_json_text = ''

        # nerd-mode JSON zoom
        self._json_zoom_px = JSON_ZOOM_BASE_PX
        self._json_zoom_label = None
        self._json_zoom_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display, self._json_zoom_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
            )

    def _create_metadata_filter_box(self) -> Adw.PreferencesGroup:
        """Creates the 'Mode', 'Date Range', and 'Title' filter rows.

        Returns:
            Adw.PreferencesGroup: A group with all the metadata filter rows
        """
        group = Adw.PreferencesGroup()
        group.set_title("Metadata")

        # mode
        mode_row = Adw.ActionRow()
        mode_row.set_title("Mode")
        mode_entry = Gtk.DropDown.new_from_strings(['nerd', 'visual'])
        mode_entry.add_css_class('stats-mode-dropdown')
        mode_entry.set_valign(Gtk.Align.CENTER)
        mode_entry.connect("notify::selected-item", self._on_mode_dropdown_changed)
        mode_row.add_suffix(mode_entry)
        group.add(mode_row)

        # visual mode format (grid dashboard vs. sharable "socials" stories)
        self.format_row = Adw.ActionRow()
        self.format_row.set_title("Format")
        self.format_row.set_sensitive(False)
        format_entry = Gtk.DropDown.new_from_strings(['grid', 'socials'])
        format_entry.add_css_class('stats-format-dropdown')
        format_entry.set_valign(Gtk.Align.CENTER)
        format_entry.connect("notify::selected-item", self._on_format_dropdown_changed)
        self.format_row.add_suffix(format_entry)
        group.add(self.format_row)

        # date range
        date_row = Adw.ExpanderRow()
        date_row.set_title("Date Range")
        date_row.set_subtitle("Not set")

        dates_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        dates_box.set_margin_start(12)
        dates_box.set_margin_end(12)
        dates_box.set_margin_top(8)
        dates_box.set_margin_bottom(8)

        # from/start
        from_date_button = Gtk.MenuButton()
        from_date_button.set_label("Start Date")
        from_date_button.set_hexpand(True)
        from_date_button.add_css_class('stats-date-button')
        from_date_button.add_css_class('stats-from-date-button')
        self._ellipsize_button_label(from_date_button)

        from_calendar = Gtk.Calendar()
        from_calendar.add_css_class('stats-calendar')
        from_popover = Gtk.Popover()
        from_popover.set_child(from_calendar)
        from_date_button.set_popover(from_popover)
        from_calendar.connect('day-selected', self._on_from_date_selected, from_date_button, from_popover, date_row)
        self._sync_calendar_on_day_click(from_calendar, self._on_from_date_selected, from_date_button, from_popover, date_row)

        dates_box.append(from_date_button)

        # to/end + clear
        end_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)

        to_date_button = Gtk.MenuButton()
        to_date_button.set_label("End Date")
        to_date_button.set_hexpand(True)
        to_date_button.add_css_class('stats-date-button')
        to_date_button.add_css_class('stats-to-date-button')
        self._ellipsize_button_label(to_date_button)

        to_calendar = Gtk.Calendar()
        to_calendar.add_css_class('stats-calendar')
        to_popover = Gtk.Popover()
        to_popover.set_child(to_calendar)
        to_date_button.set_popover(to_popover)
        to_calendar.connect('day-selected', self._on_to_date_selected, to_date_button, to_popover, date_row)
        self._sync_calendar_on_day_click(to_calendar, self._on_to_date_selected, to_date_button, to_popover, date_row)

        end_row.append(to_date_button)

        # clear button
        clear_dates_button = Gtk.Button()
        clear_dates_button.set_icon_name('user-trash-symbolic')
        clear_dates_button.set_tooltip_text('Clear date range')
        clear_dates_button.add_css_class('stats-clear-dates-button')
        clear_dates_button.connect(
            'clicked', self._on_clear_dates_clicked, from_date_button, to_date_button, date_row
        )
        end_row.append(clear_dates_button)

        dates_box.append(end_row)

        # quick-select presets
        preset_label = Gtk.Label(label="This:")
        preset_label.set_xalign(0.0)
        preset_label.add_css_class('dim-label')
        preset_label.add_css_class('stats-date-preset-label')
        preset_label.set_margin_top(6)
        dates_box.append(preset_label)

        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        preset_row.set_margin_top(2)
        for label, kind in [("Week", "week"), ("Month", "month"), ("Year", "year")]:
            preset_btn = Gtk.Button(label=label)
            preset_btn.set_hexpand(True)
            preset_btn.add_css_class('stats-date-preset-button')
            preset_btn.set_tooltip_text(f"This {label}")
            self._ellipsize_button_label(preset_btn)
            preset_btn.connect(
                'clicked', self._on_date_preset_clicked, kind,
                from_calendar, from_date_button, from_popover,
                to_calendar, to_date_button, to_popover, date_row
            )
            preset_row.append(preset_btn)
        dates_box.append(preset_row)

        date_row.add_row(dates_box)
        group.add(date_row)

        # title
        title_row = Adw.EntryRow()
        title_row.set_title('Title (e.g. "My 2025 iPod Wrapped"!)')
        title_row.add_css_class('stats-title-entry')
        title_row.connect('changed', self._on_title_entry_changed)
        group.add(title_row)

        return group

    def _create_stat_filter_box(self) -> Adw.PreferencesGroup:
        """Creates the Top 'x' filter rows.

        Returns:
            Adw.PreferencesGroup: A group with all the stat count rows
        """
        group = Adw.PreferencesGroup()
        group.set_title("Choose Your Stats")

        stats = ['artists', 'albums', 'songs', 'genres']
        for stat in stats:
            adjustment = Gtk.Adjustment(value=self.DEFAULT_MAX, lower=0, upper=100, step_increment=1, page_increment=10)
            stat_row = Adw.SpinRow.new(adjustment, climb_rate=1, digits=0)
            stat_row.set_title(f"Top {stat.capitalize()}")
            stat_row.set_value(self.DEFAULT_MAX)
            stat_row.connect('notify::value', self._on_stat_row_changed, stat)
            group.add(stat_row)

        return group

    def _on_mode_dropdown_changed(self, dropdown: Gtk.DropDown, _pspec) -> None:
        # update filter - visual mode always uses a fixed top-N, so the
        # stat-count rows don't apply there
        mode = "nerd" if dropdown.get_selected() == 0 else "visual"
        self.filters["mode"] = mode
        if self.stat_filter_box:
            self.stat_filter_box.set_sensitive(mode == "nerd")
        if self.format_row:
            self.format_row.set_sensitive(mode == "visual")

    def _on_format_dropdown_changed(self, dropdown: Gtk.DropDown, _pspec) -> None:
        self.filters["format"] = "grid" if dropdown.get_selected() == 0 else "socials"

    def _on_title_entry_changed(self, entry: Gtk.Entry) -> None:
        self.filters["wrapped_title"] = entry.get_text()

    def _on_clear_dates_clicked(
        self,
        button: Gtk.Button,
        from_date_button: Gtk.MenuButton,
        to_date_button: Gtk.MenuButton,
        date_row: Adw.ExpanderRow
    ) -> None:
        self.filters['start_date'] = None
        self.filters['end_date'] = None
        from_date_button.set_label("Start Date")
        to_date_button.set_label("End Date")
        date_row.set_subtitle("Not set")

    def _ellipsize_button_label(self, button: Gtk.Widget) -> None:
        """Shrink/ellipsize a button's label"""
        child = button.get_first_child()
        while child is not None:
            if isinstance(child, Gtk.Label):
                child.set_ellipsize(Pango.EllipsizeMode.END)
                child.set_width_chars(0)
                return
            self._ellipsize_button_label(child)
            child = child.get_next_sibling()

    def _update_date_row_subtitle(self, date_row: Adw.ExpanderRow) -> None:
        start = self.filters['start_date']
        end = self.filters['end_date']
        if not start and not end:
            date_row.set_subtitle("Not set")
            return

        def fmt(d):
            return f"{d.get_year()}-{d.get_month():02d}-{d.get_day_of_month():02d}" if d else "..."

        date_row.set_subtitle(f"{fmt(start)} → {fmt(end)}")

    def _on_stat_row_changed(self, spin_row: Adw.SpinRow, _pspec, stat: str) -> None:
        self.filters[f"max_{stat}"] = int(spin_row.get_value())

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

    def _sync_calendar_on_day_click(self, calendar: Gtk.Calendar, callback, *callback_args) -> None:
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
                GLib.idle_add(lambda: (callback(calendar, *callback_args), False)[1])

        gesture = Gtk.GestureClick()
        gesture.connect('released', on_released)
        day_grid.add_controller(gesture)

    def _on_from_date_selected(self, calendar: Gtk.Calendar, button: Gtk.MenuButton, popover: Gtk.Popover, date_row: Adw.ExpanderRow) -> None:
        # update label
        date = calendar.get_date()
        button.set_label(f"{date.get_year()}-{date.get_month():02d}-{date.get_day_of_month():02d}")
        # update stat
        self.filters['start_date'] = date
        self._update_date_row_subtitle(date_row)
        popover.popdown()

    def _on_to_date_selected(self, calendar: Gtk.Calendar, button: Gtk.MenuButton, popover: Gtk.Popover, date_row: Adw.ExpanderRow) -> None:
        # update label
        date = calendar.get_date()
        button.set_label(f"{date.get_year()}-{date.get_month():02d}-{date.get_day_of_month():02d}")
        # update stat
        self.filters['end_date'] = date
        self._update_date_row_subtitle(date_row)
        popover.popdown()

    def _select_calendar_day(self, calendar: Gtk.Calendar, date) -> None:
        """Programmatically selects a day on the given calendar"""
        glib_date = GLib.DateTime.new_local(date.year, date.month, date.day, 0, 0, 0)
        calendar.select_day(glib_date)

    def _on_date_preset_clicked(
        self, button: Gtk.Button, kind: str,
        from_calendar: Gtk.Calendar, from_date_button: Gtk.MenuButton, from_popover: Gtk.Popover,
        to_calendar: Gtk.Calendar, to_date_button: Gtk.MenuButton, to_popover: Gtk.Popover,
        date_row: Adw.ExpanderRow
    ) -> None:
        """Applies a quick date-range preset (This Week/Month/Year)"""
        import datetime
        today = datetime.date.today()
        if kind == 'week':
            start = today - datetime.timedelta(days=today.weekday())
        elif kind == 'month':
            start = today.replace(day=1)
        else:
            start = today.replace(month=1, day=1)

        # select + apply directly
        self._select_calendar_day(from_calendar, start)
        self._on_from_date_selected(from_calendar, from_date_button, from_popover, date_row)

        self._select_calendar_day(to_calendar, today)
        self._on_to_date_selected(to_calendar, to_date_button, to_popover, date_row)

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

    def _nerd_mode_stats_view(self, results: dict) -> Gtk.Widget:
        """Creates a card-wrapped JSON code block view of the given results"""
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
        self._last_json_text = text

        # dark mode <3
        scheme_manager = GtkSource.StyleSchemeManager.get_default()
        dark_scheme = scheme_manager.get_scheme("Adwaita-dark")
        if dark_scheme:
            buffer.set_style_scheme(dark_scheme)

        # finish code block setup
        source_view = GtkSource.View(buffer=buffer)
        source_view.set_show_line_numbers(True)
        source_view.set_editable(False)
        source_view.set_wrap_mode(Gtk.WrapMode.WORD)
        source_view.set_monospace(True)
        source_view.add_css_class('nerd-mode-json-view')

        # card wrapper
        overlay = Gtk.Overlay()
        overlay.set_child(source_view)
        overlay.add_overlay(self._create_json_zoom_controls())

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class('nerd-mode-json-card')
        card.append(overlay)

        self._apply_json_zoom()
        return card

    def _create_json_zoom_controls(self) -> Gtk.Box:
        """Creates the floating JSON view toolbar (zoom controls for now;
        clipboard-copy and export icons will join this same toolbar later)"""
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        toolbar.set_halign(Gtk.Align.END)
        toolbar.set_valign(Gtk.Align.START)
        toolbar.set_margin_top(8)
        toolbar.set_margin_end(8)
        toolbar.add_css_class('nerd-mode-json-toolbar')

        zoom_out_btn = Gtk.Button()
        zoom_out_btn.set_icon_name('zoom-out-symbolic')
        zoom_out_btn.add_css_class('flat')
        zoom_out_btn.add_css_class('circular')
        zoom_out_btn.set_tooltip_text('Zoom out')
        zoom_out_btn.connect('clicked', lambda btn: self._adjust_json_zoom(-JSON_ZOOM_STEP_PX))
        toolbar.append(zoom_out_btn)

        self._json_zoom_label = Gtk.Label()
        self._json_zoom_label.add_css_class('nerd-mode-zoom-label')
        toolbar.append(self._json_zoom_label)

        zoom_in_btn = Gtk.Button()
        zoom_in_btn.set_icon_name('zoom-in-symbolic')
        zoom_in_btn.add_css_class('flat')
        zoom_in_btn.add_css_class('circular')
        zoom_in_btn.set_tooltip_text('Zoom in')
        zoom_in_btn.connect('clicked', lambda btn: self._adjust_json_zoom(JSON_ZOOM_STEP_PX))
        toolbar.append(zoom_in_btn)

        separator = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        separator.set_margin_top(2)
        separator.set_margin_bottom(2)
        toolbar.append(separator)

        copy_btn = Gtk.Button()
        copy_btn.set_icon_name('edit-copy-symbolic')
        copy_btn.add_css_class('flat')
        copy_btn.add_css_class('circular')
        copy_btn.set_tooltip_text('Copy JSON to clipboard')
        copy_btn.connect('clicked', self._on_copy_json_clicked)
        toolbar.append(copy_btn)

        export_btn = Gtk.Button()
        export_btn.set_icon_name('document-save-symbolic')
        export_btn.add_css_class('flat')
        export_btn.add_css_class('circular')
        export_btn.set_tooltip_text('Export JSON to file')
        export_btn.connect('clicked', self._on_export_json_clicked)
        toolbar.append(export_btn)

        self._update_json_zoom_label()
        return toolbar

    def _adjust_json_zoom(self, delta_px: int) -> None:
        new_px = max(JSON_ZOOM_MIN_PX, min(JSON_ZOOM_MAX_PX, self._json_zoom_px + delta_px))
        if new_px != self._json_zoom_px:
            self._json_zoom_px = new_px
            self._apply_json_zoom()
            self._update_json_zoom_label()

    def _apply_json_zoom(self) -> None:
        self._json_zoom_provider.load_from_string(
            f'.nerd-mode-json-view {{ font-size: {self._json_zoom_px}px; }}'
        )

    def _update_json_zoom_label(self) -> None:
        if self._json_zoom_label is not None:
            percent = round(self._json_zoom_px / JSON_ZOOM_BASE_PX * 100)
            self._json_zoom_label.set_label(f"{percent}%")

    def _default_json_filename(self) -> str:
        title = self.filters.get('wrapped_title', '').strip()
        safe_title = re.sub(r'[^\w\-]+', '_', title).strip('_') if title else ''
        return f"{safe_title or 'ipod_wrapped'}.json"

    def _on_copy_json_clicked(self, button: Gtk.Button) -> None:
        if not self._last_json_text:
            return
        button.get_display().get_clipboard().set(self._last_json_text)
        if self.success_banner:
            show_banner(self.success_banner, "Copied JSON to clipboard")

    def _on_export_json_clicked(self, button: Gtk.Button) -> None:
        if not self._last_json_text:
            return

        dialog = Gtk.FileDialog()
        dialog.set_initial_name(self._default_json_filename())
        dialog.save(button.get_root(), None, self._on_export_json_save_finish)

    def _on_export_json_save_finish(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            file = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                if self.error_banner:
                    # GLib.Error.message is real; the gi astroid brain doesn't model it
                    show_banner(self.error_banner, f"Failed to export JSON: {e.message}")  # pylint: disable=no-member
            return

        try:
            with open(file.get_path(), 'w', encoding='utf-8') as f:
                f.write(self._last_json_text)
            if self.success_banner:
                show_banner(self.success_banner, f"Exported to {file.get_basename()}")
        except OSError as e:
            if self.error_banner:
                show_banner(self.error_banner, f"Failed to export JSON: {e}")

    # visual mode "stats dashboard": a grid of category cards, each with
    # its own top-N ranked list, cover art, and a user-pickable background
    # color
    VISUAL_CATEGORY_META = {
        'artists': ("Top Artists", 'artist'),
        'albums': ("Top Albums", 'album'),
        'songs': ("Top Songs", 'song'),
        'genres': ("Top Genres", 'genre'),
    }

    def _visual_mode_stats_view(self, results: dict) -> Gtk.Widget:
        """Creates the visual mode "grid" stats dashboard for the given results"""
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        container.add_css_class('visual-mode-container')
        container.set_vexpand(True)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.set_halign(Gtk.Align.END)

        hide_tools_check = Gtk.CheckButton(label="Hide config tools")
        header.append(hide_tools_check)

        save_all_btn = Gtk.Button(label="Save All as Images")
        save_all_btn.add_css_class('flat')
        header.append(save_all_btn)
        container.append(header)

        prefs = load_visual_prefs()
        saved_colors = prefs.get('colors', {})
        fallback_art_paths = collect_art_paths(results)

        grid = EqualGrid(rows=2, cols=2, spacing=VISUAL_GRID_SPACING)
        grid.add_css_class('visual-mode-grid')
        cards = []

        for category, (title, entry_key) in self.VISUAL_CATEGORY_META.items():
            entries = results['data'].get(f'top_{category}', [])
            card, header_icons = self._create_visual_category_card(
                category, title, entry_key, entries, fallback_art_paths, saved_colors
            )
            grid.add_child(card)
            cards.append((category, title, card, header_icons))

        overlay = Gtk.Overlay()
        overlay.set_child(grid)
        overlay.set_vexpand(True)

        total_mins = results['data'].get('total_listened_mins', 0)
        badge = self._create_total_minutes_badge(total_mins)
        overlay.add_overlay(badge)
        overlay.connect('get-child-position', self._position_total_badge, badge)

        container.append(overlay)

        all_icons = [icon for _c, _t, _card, icons in cards for icon in icons]
        hide_tools_check.connect(
            'toggled', lambda chk: [icon.set_visible(not chk.get_active()) for icon in all_icons]
        )

        save_all_btn.connect('clicked', lambda btn: self._on_save_all_visual_clicked(btn, cards))
        return container

    def _create_total_minutes_badge(self, total_mins: int) -> Gtk.Widget:
        """Creates the floating badge showing total minutes listened, meant
        to sit centered over the point where all 4 grid cards meet"""
        badge = Gtk.Box()
        badge.set_size_request(VISUAL_BADGE_SIZE, VISUAL_BADGE_SIZE)
        badge.add_css_class('visual-mode-total-badge')

        # Gtk.Box only honors align on its cross axis, so expand+CENTER is
        # needed on both axes here to land dead-center
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        content.set_hexpand(True)
        content.set_vexpand(True)
        content.set_halign(Gtk.Align.CENTER)
        content.set_valign(Gtk.Align.CENTER)

        num_label = Gtk.Label(label=str(total_mins))
        num_label.set_halign(Gtk.Align.CENTER)
        num_label.add_css_class('visual-mode-total-badge-number')
        content.append(num_label)

        unit = 'min' if total_mins == 1 else 'mins'
        caption_label = Gtk.Label(label=f"{unit} listened")
        caption_label.set_halign(Gtk.Align.CENTER)
        caption_label.set_wrap(True)
        caption_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        caption_label.set_justify(Gtk.Justification.CENTER)
        caption_label.add_css_class('visual-mode-total-badge-caption')
        content.append(caption_label)

        badge.append(content)
        return badge

    def _position_total_badge(self, overlay: Gtk.Overlay, widget: Gtk.Widget, allocation: Gdk.Rectangle, badge: Gtk.Widget) -> bool:
        if widget is not badge:
            return False
        _, nat_w, _, _ = widget.measure(Gtk.Orientation.HORIZONTAL, -1)
        _, nat_h, _, _ = widget.measure(Gtk.Orientation.VERTICAL, nat_w)
        width = max(nat_w, VISUAL_BADGE_SIZE)
        height = max(nat_h, VISUAL_BADGE_SIZE)
        allocation.x = round((overlay.get_width() - width) / 2)
        allocation.y = round((overlay.get_height() - height) / 2)
        allocation.width = width
        allocation.height = height
        return True

    def _create_visual_category_card(
        self, category: str, title: str, entry_key: str, entries: List[dict],
        fallback_art_paths: List[str], saved_colors: dict
    ) -> tuple:
        """Creates one category card for the visual mode grid dashboard.

        Returns:
            tuple: (card widget, (color_btn, save_btn) - hidden before export
                so a saved image only ever contains the colored card itself)
        """
        css_class = f'visual-card-{category}'

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.set_size_request(VISUAL_CARD_MIN_WIDTH, -1)
        card.add_css_class('visual-mode-card')
        card.add_css_class(css_class)

        # apply saved/default background color
        color_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(display, color_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        default_hex = saved_colors.get(category, VISUAL_DEFAULT_CATEGORY_COLORS[category])
        color_provider.load_from_string(f'.{css_class} {{ background-color: {default_hex}; }}')
        current_hex = [default_hex]

        # header: title, color picker, save-as-image
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        title_label = Gtk.Label(label=title)
        title_label.set_xalign(0.0)
        title_label.set_hexpand(True)
        title_label.set_wrap(True)
        title_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        title_label.add_css_class('visual-mode-card-title')
        header.append(title_label)

        color_dialog = Gtk.ColorDialog()
        color_btn = Gtk.Button()
        color_btn.set_icon_name('color-select-symbolic')
        color_btn.add_css_class('flat')
        color_btn.add_css_class('circular')
        color_btn.add_css_class('visual-mode-color-btn')
        color_btn.set_tooltip_text(f"Change {title} color")
        color_btn.connect(
            'clicked', self._on_visual_color_btn_clicked, category, css_class, color_provider, color_dialog, current_hex
        )
        header.append(color_btn)

        save_btn = Gtk.Button()
        save_btn.set_icon_name('document-save-symbolic')
        save_btn.add_css_class('flat')
        save_btn.add_css_class('circular')
        save_btn.set_tooltip_text(f"Save {title} as image")
        save_btn.connect(
            'clicked', lambda btn: self._on_save_visual_card_clicked(btn, card, category, (color_btn, save_btn))
        )
        header.append(save_btn)

        card.append(header)

        # shared tracker so repeat-needing entries spread across fallback art
        used_art_paths = set()
        for i, entry in enumerate(entries, start=1):
            card.append(self._create_visual_entry_row(i, entry, entry_key, category, fallback_art_paths, used_art_paths))

        return card, (color_btn, save_btn)

    def _create_visual_entry_row(
        self, rank: int, entry: dict, entry_key: str, category: str,
        fallback_art_paths: List[str], used_art_paths: set
    ) -> Gtk.Widget:
        """Creates one ranked entry row (art + name + secondary line) for a
        card."""
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        rank_label = Gtk.Label(label=str(rank))
        rank_label.add_css_class('visual-mode-rank-label')
        row.append(rank_label)

        # never leave art blank if any art exists anywhere in the results -
        # worst case, reuse another entry's art rather than a blank tile
        art_path = resolve_entry_art(entry, fallback_art_paths, used_art_paths)
        if art_path:
            texture = round_image(art_path, VISUAL_CARD_ART_SIZE, 8)
            image = Gtk.Picture.new_for_paintable(texture)
            image.set_content_fit(Gtk.ContentFit.COVER)
        else:
            image = Gtk.Box()
            image.add_css_class('visual-mode-art-placeholder')

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        text_box.set_valign(Gtk.Align.CENTER)

        name_label = Gtk.Label(label=str(entry.get(entry_key, '')))
        name_label.set_xalign(0.0)
        name_label.set_wrap(True)
        name_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        name_label.set_lines(2)
        name_label.set_ellipsize(Pango.EllipsizeMode.END)
        name_label.add_css_class('visual-mode-entry-name')
        text_box.append(name_label)

        if category == 'songs':
            secondary = f"{entry.get('artist', '')} • {entry.get('total_plays', 0)} plays"
        elif category == 'albums':
            secondary = f"{entry.get('artist', '')} • {entry.get('total_elapsed_mins', 0)} min"
        else:
            secondary = f"{entry.get('total_elapsed_mins', 0)} min"

        secondary_label = Gtk.Label(label=secondary)
        secondary_label.set_xalign(0.0)
        secondary_label.set_wrap(True)
        secondary_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        secondary_label.set_lines(1)
        secondary_label.set_ellipsize(Pango.EllipsizeMode.END)
        secondary_label.add_css_class('visual-mode-entry-secondary')
        text_box.append(secondary_label)

        image_text_row = ImageTextRow(
            VISUAL_CARD_ART_MIN, VISUAL_CARD_ART_SIZE, 10, VISUAL_CARD_MIN_TEXT_WIDTH, image, text_box
        )
        image_text_row.set_hexpand(True)
        row.append(image_text_row)
        return row

    def _on_visual_color_btn_clicked(
        self, button: Gtk.Button, category: str, css_class: str,
        provider: Gtk.CssProvider, dialog: Gtk.ColorDialog, current_hex: List[str]
    ) -> None:
        rgba = Gdk.RGBA()
        rgba.parse(current_hex[0])
        dialog.choose_rgba(
            button.get_root(), rgba, None,
            lambda d, r: self._on_visual_color_chosen(d, r, category, css_class, provider, current_hex)
        )

    def _on_visual_color_chosen(
        self, dialog: Gtk.ColorDialog, result: Gio.AsyncResult, category: str,
        css_class: str, provider: Gtk.CssProvider, current_hex: List[str]
    ) -> None:
        try:
            rgba = dialog.choose_rgba_finish(result)
        except GLib.Error:
            return  # dialog dismissed/cancelled

        hex_color = '#{:02x}{:02x}{:02x}'.format(
            round(rgba.red * 255), round(rgba.green * 255), round(rgba.blue * 255)
        )
        current_hex[0] = hex_color
        provider.load_from_string(f'.{css_class} {{ background-color: {hex_color}; }}')
        save_visual_color(category, hex_color)

    def _export_widgets_hidden(self, widgets_to_hide: List[Gtk.Widget], action) -> None:
        """Temporarily hides the given widgets (e.g. a card's save/color
        icons), lets layout settle, runs `action`, then restores them - so
        an exported image never includes UI chrome or extra background."""
        for widget in widgets_to_hide:
            widget.set_visible(False)

        def do_action() -> bool:
            try:
                action()
            finally:
                for widget in widgets_to_hide:
                    widget.set_visible(True)
            return False

        # two idle hops: one lets the hide take effect in layout/draw, the
        # second runs after that frame has actually settled
        GLib.idle_add(lambda: (GLib.idle_add(do_action), False)[1])

    def _on_save_visual_card_clicked(self, button: Gtk.Button, card: Gtk.Widget, category: str, icons: tuple) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_initial_name(f"{category}.png")
        dialog.save(button.get_root(), None, lambda d, r: self._on_save_visual_card_finish(d, r, card, category, icons))

    def _on_save_visual_card_finish(
        self, dialog: Gtk.FileDialog, result: Gio.AsyncResult, card: Gtk.Widget, category: str, icons: tuple
    ) -> None:
        try:
            file = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                if self.error_banner:
                    # GLib.Error.message is real; the gi astroid brain doesn't model it
                    show_banner(self.error_banner, f"Failed to save image: {e.message}")  # pylint: disable=no-member
            return

        def do_save():
            try:
                widget_to_png(card, file.get_path())
                if self.success_banner:
                    show_banner(self.success_banner, f"Saved to {file.get_basename()}")
            except (OSError, GLib.Error) as e:
                if self.error_banner:
                    show_banner(self.error_banner, f"Failed to save image: {e}")

        self._export_widgets_hidden(list(icons), do_save)

    def _on_save_all_visual_clicked(self, button: Gtk.Button, cards: List[tuple]) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_initial_name("ipod_wrapped_visuals.zip")
        dialog.save(button.get_root(), None, lambda d, r: self._on_save_all_visual_finish(d, r, cards))

    def _on_save_all_visual_finish(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult, cards: List[tuple]) -> None:
        try:
            file = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                if self.error_banner:
                    # GLib.Error.message is real; the gi astroid brain doesn't model it
                    show_banner(self.error_banner, f"Failed to save images: {e.message}")  # pylint: disable=no-member
            return

        def do_save_all():
            try:
                with zipfile.ZipFile(file.get_path(), 'w', zipfile.ZIP_DEFLATED) as zf:
                    for category, _title, card, _icons in cards:
                        zf.writestr(f"{category}.png", widget_to_png_bytes(card))
                if self.success_banner:
                    show_banner(self.success_banner, f"Saved {len(cards)} images to {file.get_basename()}")
            except (OSError, GLib.Error) as e:
                if self.error_banner:
                    show_banner(self.error_banner, f"Failed to save images: {e}")

        all_icons = [icon for _c, _t, _card, icons in cards for icon in icons]
        self._export_widgets_hidden(all_icons, do_save_all)

    # visual mode "socials" format: fixed-resolution, phone-story-shaped
    # (9:16) images meant for sharing.
    def _socials_mode_stats_view(self, results: dict) -> Gtk.Widget:
        """Creates the visual mode "socials" story previews for the given results"""
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        container.add_css_class('socials-mode-container')
        container.set_vexpand(True)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hide_tools_check = Gtk.CheckButton(label="Hide config tools")
        header.append(hide_tools_check)

        save_all_btn = Gtk.Button(label="Save All as Images")
        save_all_btn.add_css_class('flat')
        header.append(save_all_btn)
        container.append(header)

        prefs = load_visual_prefs()
        saved_colors = prefs.get('colors', {})
        fallback_art_paths = collect_art_paths(results)

        row = StoryRow(STORY_WIDTH / STORY_HEIGHT, STORY_PREVIEW_MIN_HEIGHT, STORY_PREVIEW_MAX_HEIGHT, spacing=20)
        row.add_css_class('socials-story-row')

        story_refs = []  # (name, surface_ref) - surface_ref[0] is always current
        tool_widgets = []

        for category, (title, entry_key) in self.VISUAL_CATEGORY_META.items():
            entries = results['data'].get(f'top_{category}', [])
            default_hex = saved_colors.get(category, VISUAL_DEFAULT_CATEGORY_COLORS[category])
            surface_ref = [render_category_story(title, entries, entry_key, category, default_hex, fallback_art_paths)]

            preview, picture, save_btn, color_btn = self._create_story_preview(category, surface_ref, allow_color=True)
            color_dialog = Gtk.ColorDialog()
            current_hex = [default_hex]
            color_btn.set_tooltip_text(f"Change {title} color")
            color_btn.connect(
                'clicked', self._on_story_color_btn_clicked, color_dialog, current_hex,
                category, title, entries, entry_key, fallback_art_paths, picture, surface_ref
            )

            row.add_child(preview)
            story_refs.append((category, surface_ref))
            tool_widgets.extend([save_btn, color_btn])

        top_artists = results['data'].get('top_artists', [])
        hero_art = None
        if top_artists:
            hero_art = resolve_entry_art(top_artists[0], fallback_art_paths)
        elif fallback_art_paths:
            hero_art = fallback_art_paths[0]
        summary_ref = [render_summary_story(results, hero_art, self.filters.get('wrapped_title', ''))]
        summary_preview, _pic, summary_save_btn, _cb = self._create_story_preview('summary', summary_ref, allow_color=False)
        row.add_child(summary_preview)
        story_refs.append(('summary', summary_ref))
        tool_widgets.append(summary_save_btn)

        total_mins = results['data'].get('total_listened_mins', 0)
        collage_art = collect_collage_art_paths(results, VISUAL_MODE_TOP_N * 2)
        collage_ref = [render_minutes_collage_story(total_mins, collage_art)]
        collage_preview, _pic2, collage_save_btn, _cb2 = self._create_story_preview(
            'minutes_listened', collage_ref, allow_color=False
        )
        row.add_child(collage_preview)
        story_refs.append(('minutes_listened', collage_ref))
        tool_widgets.append(collage_save_btn)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        scroller.set_vexpand(True)
        scroller.set_child(row)

        container.append(self._wrap_with_scroll_arrows(scroller))

        hide_tools_check.connect(
            'toggled', lambda chk: [w.set_visible(not chk.get_active()) for w in tool_widgets]
        )
        save_all_btn.connect('clicked', lambda btn: self._on_save_all_stories_clicked(btn, story_refs))
        return container

    def _wrap_with_scroll_arrows(self, scroller: Gtk.ScrolledWindow) -> Gtk.Widget:
        """Adds physical left/right arrow buttons over a horizontally
        scrolling widget, alongside its normal scrollbar."""
        overlay = Gtk.Overlay()
        overlay.set_child(scroller)
        overlay.set_vexpand(True)

        hadj = scroller.get_hadjustment()

        def step(delta_sign):
            step_amount = hadj.get_page_size() * 0.9 * delta_sign
            new_value = max(hadj.get_lower(), min(hadj.get_upper() - hadj.get_page_size(), hadj.get_value() + step_amount))
            hadj.set_value(new_value)

        left_btn = Gtk.Button()
        left_btn.set_icon_name('go-previous-symbolic')
        left_btn.add_css_class('flat')
        left_btn.add_css_class('circular')
        left_btn.add_css_class('socials-scroll-arrow')
        left_btn.set_halign(Gtk.Align.START)
        left_btn.set_valign(Gtk.Align.CENTER)
        left_btn.connect('clicked', lambda btn: step(-1))
        overlay.add_overlay(left_btn)

        right_btn = Gtk.Button()
        right_btn.set_icon_name('go-next-symbolic')
        right_btn.add_css_class('flat')
        right_btn.add_css_class('circular')
        right_btn.add_css_class('socials-scroll-arrow')
        right_btn.set_halign(Gtk.Align.END)
        right_btn.set_valign(Gtk.Align.CENTER)
        right_btn.connect('clicked', lambda btn: step(1))
        overlay.add_overlay(right_btn)

        return overlay

    def _create_story_preview(self, name: str, surface_ref: list, allow_color: bool) -> tuple:
        """Creates one phone-shaped story preview: the story image with a
        floating save.

        Returns:
            tuple: (preview widget, picture, save_btn, color_btn or None)
        """
        picture = Gtk.Picture.new_for_paintable(texture_from_surface(surface_ref[0]))
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.add_css_class('story-preview-picture')

        overlay = Gtk.Overlay()
        overlay.set_child(picture)
        overlay.add_css_class('story-preview-card')

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        toolbar.set_halign(Gtk.Align.END)
        toolbar.set_valign(Gtk.Align.START)
        toolbar.set_margin_top(10)
        toolbar.set_margin_end(10)
        toolbar.add_css_class('story-preview-toolbar')

        color_btn = None
        if allow_color:
            color_btn = Gtk.Button()
            color_btn.set_icon_name('color-select-symbolic')
            color_btn.add_css_class('flat')
            color_btn.add_css_class('circular')
            color_btn.add_css_class('visual-mode-color-btn')
            toolbar.append(color_btn)

        save_btn = Gtk.Button()
        save_btn.set_icon_name('document-save-symbolic')
        save_btn.add_css_class('flat')
        save_btn.add_css_class('circular')
        save_btn.set_tooltip_text("Save as image")
        save_btn.connect('clicked', lambda btn: self._on_save_story_clicked(btn, name, surface_ref))
        toolbar.append(save_btn)

        overlay.add_overlay(toolbar)
        return overlay, picture, save_btn, color_btn

    def _on_story_color_btn_clicked(
        self, button: Gtk.Button, dialog: Gtk.ColorDialog, current_hex: List[str],
        category: str, title: str, entries: List[dict], entry_key: str,
        fallback_art_paths: List[str], picture: Gtk.Picture, surface_ref: list
    ) -> None:
        rgba = Gdk.RGBA()
        rgba.parse(current_hex[0])
        dialog.choose_rgba(
            button.get_root(), rgba, None,
            lambda d, r: self._on_story_color_chosen(
                d, r, current_hex, category, title, entries, entry_key, fallback_art_paths, picture, surface_ref
            )
        )

    def _on_story_color_chosen(
        self, dialog: Gtk.ColorDialog, result: Gio.AsyncResult, current_hex: List[str],
        category: str, title: str, entries: List[dict], entry_key: str,
        fallback_art_paths: List[str], picture: Gtk.Picture, surface_ref: list
    ) -> None:
        try:
            rgba = dialog.choose_rgba_finish(result)
        except GLib.Error:
            return  # dialog dismissed/cancelled

        hex_color = '#{:02x}{:02x}{:02x}'.format(
            round(rgba.red * 255), round(rgba.green * 255), round(rgba.blue * 255)
        )
        current_hex[0] = hex_color
        save_visual_color(category, hex_color)

        new_surface = render_category_story(title, entries, entry_key, category, hex_color, fallback_art_paths)
        surface_ref[0] = new_surface
        picture.set_paintable(texture_from_surface(new_surface))

    def _on_save_story_clicked(self, button: Gtk.Button, name: str, surface_ref: list) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_initial_name(f"{name}.png")
        dialog.save(button.get_root(), None, lambda d, r: self._on_save_story_finish(d, r, surface_ref))

    def _on_save_story_finish(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult, surface_ref: list) -> None:
        try:
            file = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                if self.error_banner:
                    # GLib.Error.message is real; the gi astroid brain doesn't model it
                    show_banner(self.error_banner, f"Failed to save image: {e.message}")  # pylint: disable=no-member
            return

        try:
            surface_ref[0].write_to_png(file.get_path())
            if self.success_banner:
                show_banner(self.success_banner, f"Saved to {file.get_basename()}")
        except (OSError, MemoryError) as e:
            if self.error_banner:
                show_banner(self.error_banner, f"Failed to save image: {e}")

    def _on_save_all_stories_clicked(self, button: Gtk.Button, story_refs: List[tuple]) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_initial_name("ipod_wrapped_stories.zip")
        dialog.save(button.get_root(), None, lambda d, r: self._on_save_all_stories_finish(d, r, story_refs))

    def _on_save_all_stories_finish(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult, story_refs: List[tuple]) -> None:
        try:
            file = dialog.save_finish(result)
        except GLib.Error as e:
            if not e.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                if self.error_banner:
                    # GLib.Error.message is real; the gi astroid brain doesn't model it
                    show_banner(self.error_banner, f"Failed to save images: {e.message}")  # pylint: disable=no-member
            return

        try:
            with zipfile.ZipFile(file.get_path(), 'w', zipfile.ZIP_DEFLATED) as zf:
                for name, surface_ref in story_refs:
                    buf = io.BytesIO()
                    surface_ref[0].write_to_png(buf)
                    zf.writestr(f"{name}.png", buf.getvalue())
            if self.success_banner:
                show_banner(self.success_banner, f"Saved {len(story_refs)} images to {file.get_basename()}")
        except (OSError, MemoryError) as e:
            if self.error_banner:
                show_banner(self.error_banner, f"Failed to save images: {e}")

    def _show_stats(self, stats_pane: Gtk.Box) -> None:
        """Calculates stats based on self.filters and displays them
        in the given pane."""
        # setup
        results = {'metadata': {}, 'data': {}}
        for k, v in self.filters.items():
            if k == 'start_date' or k == 'end_date':
                # convert dates to str
                if v:
                    # v is a GLib.DateTime here, but self.filters is a
                    # heterogeneous dict so pylint infers str/int too
                    # pylint: disable-next=no-member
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

        # total listening time
        results['data']['total_listened_mins'] = get_total_listening_time(
            stats_data=db_stats,
            start_date=start_date,
            end_date=end_date
        )

        # breakdown by category - visual mode always uses a fixed top-N
        mode = self.filters['mode']
        for category, cat_func in categories.items():
            n = VISUAL_MODE_TOP_N if mode == 'visual' else self.filters[f'max_{category}']
            top = cat_func(n=n, stats_data=db_stats)
            results['data'][f'top_{category}'] = top

        # clear
        self._clear_pane(stats_pane)

        if mode == 'nerd':
            # nerd mode -- json
            stats_view = self._nerd_mode_stats_view(results)
            stats_pane.append(stats_view)
        elif mode == 'visual':
            # visual mode -- grid dashboard or phone-story-sized "socials" cards
            if self.filters['format'] == 'socials':
                stats_view = self._socials_mode_stats_view(results)
            else:
                stats_view = self._visual_mode_stats_view(results)
            stats_pane.append(stats_view)

    def create_wrapped_box(self, stats_pane: Gtk.Box) -> Gtk.Box:
        """Creates a box with all the Wrapped page filters
        and displays the search results in the given stats pane"""
        # setup
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        box.add_css_class('stats-pg-filters')

        # add sub-boxes
        metadata_box = self._create_metadata_filter_box()
        self.stat_filter_box = self._create_stat_filter_box()
        box.append(metadata_box)
        box.append(self.stat_filter_box)

        # calc explainer link + generate button
        action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        calc_link = Gtk.Button()
        calc_link.set_label("How is this calculated?")
        calc_link.add_css_class('flat')
        calc_link.add_css_class('dim-label')
        calc_link.add_css_class('calc-explainer-link')
        calc_link.set_halign(Gtk.Align.CENTER)
        calc_link.connect('clicked', self._on_calc_explainer_clicked)
        action_box.append(calc_link)

        generate_btn = Gtk.Button()
        generate_btn.set_label("Generate")
        generate_btn.set_size_request(60, 30)
        generate_btn.add_css_class('stats-pg-generate-btn')
        generate_btn.connect("clicked", lambda btn: self._show_stats(stats_pane))
        action_box.append(generate_btn)

        box.append(action_box)

        return box

    def _on_calc_explainer_clicked(self, button: Gtk.Button) -> None:
        """Opens a dialog explaining how the Wrapped stats are calculated"""
        dialog = Adw.Dialog()
        dialog.set_title("How Is This Calculated?")
        dialog.set_content_width(420)
        dialog.set_content_height(500)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        content.set_margin_top(10)
        content.set_margin_bottom(20)
        content.set_margin_start(20)
        content.set_margin_end(20)

        sections = [
            (
                "Valid plays",
                'A play only counts if you listened to at least half the track, or 4 '
                'minutes — whichever is shorter (tracks under 30 seconds need the '
                'full 30). This mirrors Last.fm\'s scrobbling rule, and filters accidental '
                'skips and button bumps out of every stat below, including total listening '
                'time.',
                'valid = elapsed ≥ min(length × 0.5, 4:00)\n'
                '(elapsed ≥ 0:30 if length ≤ 0:30)\n\n'
                'e.g. a 3:20 song needs ≥ 1:40 played; an 8:00 song\n'
                'only needs the 4:00 cap, not half its length'
            ),
            (
                "Top Songs vs. everything else",
                'Top Songs ranks by how many times you played it. Top Artists, Albums, and '
                'Genres rank by total time spent listening instead. This split matches how '
                'Spotify Wrapped calculates its own Top lists.',
                'e.g. "Song A" played 40× at 2 min each ranks above\n'
                '"Song B" played 10× at 6 min each in Top Songs —\n'
                'even though B was listened to longer overall'
            ),
            (
                "Genres",
                'A song tagged with multiple genres has its listening time split evenly '
                'across them, so one multi-tagged song can\'t inflate several genres by its '
                'full duration.',
                'e.g. a song tagged "rock, pop, indie" with 30 min\n'
                'listened credits 10 min each (30 ÷ 3) to Rock, Pop,\n'
                'and Indie — not 30 min to each'
            ),
        ]

        for heading, body, example in sections:
            heading_label = Gtk.Label(label=heading)
            heading_label.set_xalign(0.0)
            heading_label.add_css_class('calc-explainer-heading')
            content.append(heading_label)

            body_label = Gtk.Label(label=body)
            body_label.set_wrap(True)
            body_label.set_xalign(0.0)
            body_label.set_justify(Gtk.Justification.LEFT)
            body_label.add_css_class('settings-explainer')
            body_label.add_css_class('calc-explainer-body')
            content.append(body_label)

            example_label = Gtk.Label(label=example)
            example_label.set_wrap(True)
            example_label.set_xalign(0.0)
            example_label.set_justify(Gtk.Justification.LEFT)
            example_label.add_css_class('calc-explainer-example')
            content.append(example_label)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.set_child(content)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.set_content(scroller)
        header_bar = Adw.HeaderBar()
        toolbar_view.add_top_bar(header_bar)

        dialog.set_child(toolbar_view)
        dialog.present(button)
