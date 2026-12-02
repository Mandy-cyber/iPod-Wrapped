import sys
import os
import pathlib
import shutil
import traceback
from datetime import datetime
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Gdk, Gio, GLib, Adw

from .pages import AlbumsPage, SongsPage, WrappedPage, GenresPage
from .widgets.bottom_bar import create_bottom_bar
from .widgets.banner import create_banner
from .widgets.menu_nav import create_menu_nav
from .constants import SCALE_WIDTH_BREAKPOINTS, SCALE_TIER_FACTORS
from backend.constants import DEFAULT_ALBUM_ART_DIR, STORAGE_DIR

class MainWindow(Adw.ApplicationWindow):
    """Main application window with navigation"""
    def __init__(self, app):
        super().__init__(application=app)

        # check storage dir exists
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        DEFAULT_ALBUM_ART_DIR.mkdir(parents=True, exist_ok=True)

        # include missing_album_cover.jpg in storage
        missing_cover_dest = DEFAULT_ALBUM_ART_DIR / "missing_album_cover.jpg"
        if not missing_cover_dest.exists():
            missing_cover_src = pathlib.Path(__file__).parent.parent / "storage" / "album_art" / "missing_album_cover.jpg"
            if missing_cover_src.exists():
                shutil.copy2(missing_cover_src, missing_cover_dest)

        # setup css
        css_provider = Gtk.CssProvider()
        css_path = pathlib.Path(__file__).parent / "gtk_style.css"
        if css_path.exists():
            css_provider.load_from_path(str(css_path))
        else:
            print(f"warning: css file not found at {css_path}")
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        # window params
        self.set_default_size(650, 500)
        self.set_title("iPod Wrapped")

        # responsive font scaling
        self._setup_responsive_scaling()

        # main container
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(main_box)

        # setup view stack
        self.stack = Adw.ViewStack()
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)

        # banner placeholders
        self.error_banner = create_banner("", "error")
        self.success_banner = create_banner("", "success")

        # add pages to stack
        start_time = datetime.now()
        print("Loading genres...")
        self.genres_page = GenresPage(self.toggle_bottom_bar)
        print("Loading albums...")
        self.albums_page = AlbumsPage(self.toggle_bottom_bar)
        print("Loading songs...")
        self.songs_page = SongsPage(self.toggle_bottom_bar)
        print("Loading wrapped...")
        self.wrapped_page = WrappedPage(self.toggle_bottom_bar, self.error_banner, self.success_banner)
        print(f"Ready in {(datetime.now() - start_time).total_seconds():.2f}s")

        # page titles w/icons
        self.stack.add_titled_with_icon(self.genres_page, "genres", "Genres", "view-list-symbolic")
        self.stack.add_titled_with_icon(self.albums_page, "albums", "Albums", "media-optical-symbolic")
        self.stack.add_titled_with_icon(self.songs_page, "songs", "Songs", "audio-x-generic-symbolic")
        self.stack.add_titled_with_icon(self.wrapped_page, "wrapped", "Wrapped", "starred-symbolic")

        # create view switcher
        view_switcher = Adw.ViewSwitcher()
        view_switcher.set_stack(self.stack)
        view_switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)

        # create header bar
        header_bar = Adw.HeaderBar()
        header_bar.set_title_widget(view_switcher)
        main_box.append(header_bar)

        # wrap stack in overlay for floating menu button
        self.overlay = Gtk.Overlay()
        self.overlay.set_child(self.stack)

        # create menu nav button + 'Start Wrapped' dialog
        self.menu_btn, self.open_start_wrapped_dialog = create_menu_nav(
            self.overlay, self, self.error_banner,
            self.success_banner, self.refresh_all_pages
        )
        self.overlay.add_overlay(self.menu_btn)
        self.genres_page.set_start_wrapped_callback(self.open_start_wrapped_dialog)

        # add overlay to main box
        main_box.append(self.overlay)

        # create bottom bar
        self.bottom_bar_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.bottom_bar_container.set_hexpand(True)
        self.collapsed_bar, self.expanded_bar = create_bottom_bar(self.toggle_bottom_bar)
        self.bottom_bar_container.append(self.collapsed_bar)
        self.bottom_bar_container.append(self.expanded_bar)

        self.bottom_bar_expanded = False

        # add bar to main box
        main_box.append(self.bottom_bar_container)

        # place banners (flush with bottom of window)
        main_box.append(self.error_banner)
        main_box.append(self.success_banner)

    def _setup_responsive_scaling(self) -> None:
        """Registers an Adw.Breakpoint per scale-N tier to swap font-size
        CSS classes as the window resizes (see gtk_style.css)."""
        boundaries = SCALE_WIDTH_BREAKPOINTS

        for tier in SCALE_TIER_FACTORS:
            min_w = boundaries[tier - 1] if tier > 0 else None
            max_w = boundaries[tier] if tier < len(boundaries) else None

            condition = None
            if min_w is not None:
                condition = Adw.BreakpointCondition.parse(f"min-width: {min_w}sp")
            if max_w is not None:
                max_condition = Adw.BreakpointCondition.parse(f"max-width: {max_w}sp")
                condition = Adw.BreakpointCondition.new_and(condition, max_condition) if condition else max_condition

            css_class = f"scale-{tier}"
            breakpoint = Adw.Breakpoint.new(condition)
            breakpoint.connect("apply", lambda bp, c=css_class: self.add_css_class(c))
            breakpoint.connect("unapply", lambda bp, c=css_class: self.remove_css_class(c))
            self.add_breakpoint(breakpoint)

    def refresh_all_pages(self, done_callback=None) -> None:
        """Refresh all pages, yielding to the main loop between each"""
        pages = [self.albums_page, self.genres_page, self.songs_page, self.wrapped_page]
        pages = [p for p in pages if hasattr(p, 'refresh')]

        def refresh_next(remaining):
            if remaining:
                remaining[0].refresh()
                GLib.idle_add(refresh_next, remaining[1:])
            elif done_callback:
                done_callback()
            return False

        GLib.idle_add(refresh_next, pages)

    def toggle_bottom_bar(self) -> None:
        """Toggle between collapsed and expanded bottom bar"""
        self.bottom_bar_expanded = not self.bottom_bar_expanded

        if self.bottom_bar_expanded:
            self.stack.set_visible(False)
            self.collapsed_bar.set_visible(False)
            self.expanded_bar.set_visible(True)
            self.expanded_bar.set_vexpand(True)
        else:
            self.stack.set_visible(True)
            self.collapsed_bar.set_visible(True)
            self.expanded_bar.set_visible(False)
            self.expanded_bar.set_vexpand(False)


class iPodWrappedApp(Adw.Application):
    """GTK Application wrapper"""
    def __init__(self):
        super().__init__(
            application_id="io.github.Mandy_cyber.iPodWrapped",
            flags=Gio.ApplicationFlags.NON_UNIQUE
        )

    def do_activate(self):
        style_manager = Adw.StyleManager.get_default()
        style_manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)

        win = MainWindow(self)
        win.present()

def setup_logging():
    """Redirect stdout/stderr to a central log file"""
    try:
        # setup log file
        log_dir = pathlib.Path(__file__).parent.parent
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "ipod_wrapped.log"

        # setup redirects
        log_handle = open(log_file, 'a', buffering=1)
        sys.stdout = log_handle
        sys.stderr = log_handle

        # print helpful metadata
        print(f"\n\n{'='*60}")
        print(f"log session started at {datetime.now()}")
        print(f"python version: {sys.version}")

        print(f"{'='*60}\n")

    except Exception as e:
        pass


def run():
    """Run the application"""
    try:
        setup_logging()
        app = iPodWrappedApp()
        app.run(sys.argv)
    except Exception as e:
        print(f"\nfatal error: {e}")
        print(traceback.format_exc())
        raise


if __name__ == "__main__":
    run()
