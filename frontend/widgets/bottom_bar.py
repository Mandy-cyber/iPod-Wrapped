import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk

def create_bottom_bar(toggle_callback) -> tuple[Gtk.Box, Gtk.Box]:
    """Creates the bottom bar with collapsed and expanded views.

    Collapsed = currently playing song
    Expanded = queue UI and expanded 'currently playing'

    Args:
        toggle_callback: Function to call when toggling the bar
    """
    # collapsed view (horizontal bar)
    collapsed_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    collapsed_bar.set_hexpand(True)
    collapsed_bar.add_css_class('bottom-bar-collapsed')

    # expanded view
    expanded_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    expanded_bar.set_vexpand(True)
    expanded_bar.set_hexpand(True)
    expanded_bar.add_css_class('bottom-bar-expanded')
    expanded_bar.set_visible(False)

    collapse_container = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
    collapse_container.set_hexpand(True)

    # collapse button + spacers
    collapse_spacer_left = Gtk.Box()
    collapse_spacer_left.set_hexpand(True)
    collapse_container.append(collapse_spacer_left)

    collapse_button = create_toggle_button('pan-down-symbolic', 'bottom-bar-collapse-btn', toggle_callback)
    collapse_container.append(collapse_button)

    collapse_spacer_right = Gtk.Box()
    collapse_spacer_right.set_hexpand(True)
    collapse_container.append(collapse_spacer_right)
    expanded_bar.append(collapse_container)

    return collapsed_bar, expanded_bar

def create_toggle_button(icon_name: str, css_class: str, toggle_callback) -> Gtk.Button:
    """Creates a toggle button with given icon, styling, and callback."""
    toggle_button = Gtk.Button()
    toggle_button.set_icon_name(icon_name)
    toggle_button.add_css_class(css_class)
    toggle_button.set_halign(Gtk.Align.CENTER)
    toggle_button.set_valign(Gtk.Align.START)
    toggle_button.connect("clicked", lambda btn: toggle_callback())
    return toggle_button
