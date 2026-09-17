import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from typing import Optional
from gi.repository import Gtk, Adw, GLib

from ..widgets.stats_filters import StatsFilters
from ..constants import WRAPPED_COLLAPSE_WIDTH


class WrappedPage(Gtk.ScrolledWindow):
    """Page displaying wrapped statistics"""

    def __init__(
        self, toggle_bottom_bar_callback=None,
        error_banner: Optional[Adw.Banner] = None, success_banner: Optional[Adw.Banner] = None
    ):
        super().__init__()

        # setup
        self.toggle_bottom_bar = toggle_bottom_bar_callback
        self.stats_filter = StatsFilters(error_banner, success_banner)

        self.add_css_class('page-area')
        self.add_css_class('wrapped-page')
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)

        # (right) content pane
        sw_right = Gtk.ScrolledWindow()
        sw_right.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw_right.add_css_class('generated-stats-scrolled')
        sw_right.set_hexpand(True)
        sw_right.set_vexpand(True)

        self.right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.right_box.add_css_class('generated-stats-pane')
        sw_right.set_child(self.right_box)

        empty_state = Adw.StatusPage()
        empty_state.set_icon_name('emblem-music-symbolic')
        empty_state.set_title("No Wrapped Yet")
        empty_state.set_description("Choose your filters and hit Generate to see your stats")
        empty_state.set_vexpand(True)
        empty_state.add_css_class('wrapped-empty-state')
        self.right_box.append(empty_state)

        # (left) sidebar filters pane
        self.sw_left = Gtk.ScrolledWindow()
        self.sw_left.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.sw_left.set_vexpand(True)
        self.sw_left.set_child(self.stats_filter.create_wrapped_box(self.right_box))

        # split view - collapse sidebar into toggleable overlay
        self.split_view = Adw.OverlaySplitView()
        self.split_view.set_sidebar(self.sw_left)
        self.split_view.set_content(sw_right)
        self.split_view.set_min_sidebar_width(220)
        self.split_view.set_max_sidebar_width(420)
        self.split_view.set_sidebar_width_fraction(0.35)
        self.split_view.connect('notify::collapsed', self._update_sidebar_toggle)
        self.split_view.connect('notify::show-sidebar', self._update_sidebar_toggle)

        breakpoint_bin = Adw.BreakpointBin.new()
        breakpoint_bin.set_size_request(220, 200)
        breakpoint_bin.set_child(self.split_view)

        condition = Adw.BreakpointCondition.new_length(
            Adw.BreakpointConditionLengthType.MAX_WIDTH, WRAPPED_COLLAPSE_WIDTH, Adw.LengthUnit.PX
        )
        collapse_breakpoint = Adw.Breakpoint.new(condition)
        collapse_breakpoint.add_setter(self.split_view, 'collapsed', True)
        collapse_breakpoint.add_setter(self.split_view, 'show-sidebar', False)
        breakpoint_bin.add_breakpoint(collapse_breakpoint)

        # expand toggle
        self.expand_toggle = Gtk.Button()
        self.expand_toggle.add_css_class('flat')
        self.expand_toggle.add_css_class('circular')
        self.expand_toggle.add_css_class('wrapped-sidebar-toggle')
        self.expand_toggle.set_icon_name('pan-end-symbolic')
        self.expand_toggle.set_halign(Gtk.Align.START)
        self.expand_toggle.set_valign(Gtk.Align.CENTER)
        self.expand_toggle.set_margin_start(10)
        self.expand_toggle.set_visible(False)
        self.expand_toggle.connect('clicked', self._on_sidebar_toggle_clicked)

        # collapse toggle
        self.collapse_toggle = Gtk.Button()
        self.collapse_toggle.add_css_class('flat')
        self.collapse_toggle.add_css_class('circular')
        self.collapse_toggle.add_css_class('wrapped-sidebar-toggle')
        self.collapse_toggle.set_icon_name('pan-start-symbolic')
        self.collapse_toggle.set_halign(Gtk.Align.START)
        self.collapse_toggle.set_valign(Gtk.Align.CENTER)
        self.collapse_toggle.set_visible(False)
        self.collapse_toggle.connect('clicked', self._on_sidebar_toggle_clicked)

        overlay = Gtk.Overlay()
        overlay.set_child(breakpoint_bin)
        overlay.add_overlay(self.expand_toggle)
        overlay.add_overlay(self.collapse_toggle)

        self.set_child(overlay)

    def _on_sidebar_toggle_clicked(self, _btn: Gtk.Button) -> None:
        self.split_view.set_show_sidebar(not self.split_view.get_show_sidebar())

    def _update_sidebar_toggle(self, *_args) -> None:
        collapsed = self.split_view.get_collapsed()
        shown = self.split_view.get_show_sidebar()
        self.expand_toggle.set_visible(collapsed and not shown)
        self.collapse_toggle.set_visible(collapsed and shown)
        if collapsed and shown:
            # wait for the sidebar's slide-in layout to settle
            GLib.idle_add(self._position_collapse_toggle, priority=GLib.PRIORITY_LOW)

    def _position_collapse_toggle(self) -> bool:
        sidebar_width = self.sw_left.get_width()
        if sidebar_width > 0:
            self.collapse_toggle.set_margin_start(sidebar_width - 16)
        return False

    def refresh(self) -> None:
        """Refresh the page by reloading data from database"""
        pass
