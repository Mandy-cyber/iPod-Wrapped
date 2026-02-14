from typing import Optional, Callable, List
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw, GLib
from backend.log_parser import LogParser
from backend.helpers import generate_and_store_album_art
from backend.creds_manager import has_credentials
from .banner import show_banner, hide_banner
import threading

def create_sync_box_widgets(error_banner: Optional[Adw.Banner], success_banner: Optional[Adw.Banner], refresh_callback: Optional[Callable]) -> List[Gtk.Widget]:
    """Creates the widgets that go on the 'Start Wrapped'
    page/expanded view.

    Returns:
        list: A list of the widgets.
    """
    # text
    title = Gtk.Label(label="iPod Wrapped")
    title.add_css_class('start-wrapped-title')

    subtitle = Gtk.Label(label="Sync your Listening History")
    subtitle.add_css_class('start-wrapped-subtitle')

    explainer = Gtk.Label(label="Make sure your iPod is plugged in and accessible in your filesystem. Once confirmed, click below to pull your listening log and album covers. All songs and albums on your iPod will populate here automatically. With this we will generate/update your iPod Wrapped!\n\nThe first run will take a while, but subsequent updates will be much faster. Have fun!")
    explainer.set_wrap(True)
    explainer.set_max_width_chars(50)
    explainer.add_css_class('start-wrapped-explainer')

    # credential status
    cred_status = Gtk.Label()
    cred_status.set_wrap(True)
    cred_status.set_max_width_chars(80)

    if has_credentials():
        cred_status.set_visible(False)
    else:
        cred_status.set_markup("<span foreground='#e5a50a' weight='bold'>Last.fm credentials required: Open Settings to setup</span>")
        cred_status.add_css_class('start-wrapped-warning')

    # spinner
    spinner = Gtk.Spinner()
    spinner.set_halign(Gtk.Align.CENTER)
    spinner.set_visible(False)
    spinner.add_css_class('start-wrapped-spinner')

    # start button box
    box = Gtk.Box(spacing=6)
    icon = Gtk.Image(icon_name="drive-removable-media-usb-pendrive-symbolic")
    label = Gtk.Label(label="Start Wrapped")
    box.append(icon)
    box.append(label)

    # start button button
    start_btn = Gtk.Button(child=box)
    start_btn.add_css_class('start-wrapped-btn')
    start_btn.set_halign(Gtk.Align.CENTER)
    start_btn.set_valign(Gtk.Align.START)
    start_btn.set_sensitive(has_credentials())
    start_btn.connect("clicked", lambda btn: start_wrapped(start_btn, spinner, error_banner, success_banner, refresh_callback))

    widgets = [
        cred_status, title, subtitle, explainer, spinner, start_btn
    ]
    return widgets

def start_wrapped(button: Gtk.Button, spinner: Gtk.Spinner,
                  error_banner: Optional[Adw.Banner], success_banner: Optional[Adw.Banner], refresh_callback: Optional[Callable]) -> None:
    """Starts the log parser"""
    # check for credentials
    if not has_credentials():
        if error_banner:
            show_banner(error_banner, "Please setup Last.fm credentials in Settings first")
        return

    # hide any prev. banners
    if error_banner:
        hide_banner(error_banner)
    if success_banner:
        hide_banner(success_banner)

    # show loading icon + disable button
    button.set_sensitive(False)
    spinner.set_visible(True)
    spinner.start()

    def run_analysis():
        """Run analysis + album art generation in a background thread"""
        try:
            parser = LogParser()
            result = parser.run()
        except ValueError as e:
            result = {"error": str(e)}
        except Exception as e:
            result = {"error": f"Analysis failed: {str(e)}"}

        # generate album art while still in background
        if "error" not in result:
            try:
                generate_and_store_album_art()
            except Exception:
                pass

        GLib.idle_add(analysis_complete, result, button, spinner,
                     error_banner, success_banner, refresh_callback)

    thread = threading.Thread(target=run_analysis)
    thread.daemon = True
    thread.start()

def analysis_complete(result: dict, button: Gtk.Button,
                     spinner: Gtk.Spinner, error_banner: Optional[Adw.Banner],
                     success_banner: Optional[Adw.Banner], refresh_callback: Optional[Callable]) -> bool:
    """Called when analysis is complete to update UI"""
    if "error" in result:
        spinner.stop()
        spinner.set_visible(False)
        button.set_sensitive(True)
        if error_banner:
            show_banner(error_banner, result["error"])
    else:
        if success_banner:
            show_banner(success_banner, result["success"])
        if refresh_callback:
            def on_done():
                spinner.stop()
                spinner.set_visible(False)
                button.set_sensitive(True)
            refresh_callback(done_callback=on_done)
        else:
            spinner.stop()
            spinner.set_visible(False)
            button.set_sensitive(True)

    return False
