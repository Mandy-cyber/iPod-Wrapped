import cairo
import hashlib
import math
import os
import gi
gi.require_version('Gtk', '4.0')
gi.require_foreign('cairo')
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib

from backend.constants import ROUNDED_ART_CACHE_DIR


def rounded_art_cache_path(filename: str, size: int, radius: int, shadow: bool) -> str:
    """Builds the cache file path for a rounded version of the given image."""
    key = f"{filename}|{size}|{radius}|{shadow}"
    digest = hashlib.sha1(key.encode()).hexdigest()
    return os.path.join(ROUNDED_ART_CACHE_DIR, f"{digest}.png")


def round_image(filename, size, radius=15, shadow=True) -> Gdk.Texture:
    """Round image corners using Cairo, reusing a cached rendering from
    disk when the source file hasn't changed since it was cached."""
    cache_path = rounded_art_cache_path(filename, size, radius, shadow)
    if (os.path.exists(cache_path) and
            os.path.getmtime(cache_path) >= os.path.getmtime(filename)):
        try:
            return Gdk.Texture.new_from_filename(cache_path)
        except GLib.Error:
            pass  # cache file is corrupt/unreadable

    # load and scale with the highest-quality interpolation GdkPixbuf offers
    source = GdkPixbuf.Pixbuf.new_from_file(filename)
    src_w, src_h = source.get_width(), source.get_height()
    scale = size / max(src_w, src_h)
    width, height = max(1, round(src_w * scale)), max(1, round(src_h * scale))
    pixbuf = source.scale_simple(width, height, GdkPixbuf.InterpType.HYPER)

    # shadow config
    shadow_offset = 1
    shadow_blur = 3

    if shadow:
        canvas_width = width + shadow_blur
        canvas_height = height + shadow_blur
    else:
        canvas_width = width
        canvas_height = height

    # setup cairo
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, canvas_width, canvas_height)
    ctx = cairo.Context(surface)

    # draw shadow
    if shadow:
        ctx.new_sub_path()
        ctx.arc(width - radius + shadow_offset, radius + shadow_offset, radius, -math.pi/2, 0)
        ctx.arc(width - radius + shadow_offset, height - radius + shadow_offset, radius, 0, math.pi/2)
        ctx.arc(radius + shadow_offset, height - radius + shadow_offset, radius, math.pi/2, math.pi)
        ctx.arc(radius + shadow_offset, radius + shadow_offset, radius, math.pi, 3*math.pi/2)
        ctx.close_path()
        ctx.set_source_rgba(0, 0, 0, 0.15)
        ctx.fill()

    # draw rounded rectangle
    ctx.new_sub_path()
    ctx.arc(width - radius, radius, radius, -math.pi/2, 0)
    ctx.arc(width - radius, height - radius, radius, 0, math.pi/2)
    ctx.arc(radius, height - radius, radius, math.pi/2, math.pi)
    ctx.arc(radius, radius, radius, math.pi, 3*math.pi/2)
    ctx.close_path()
    ctx.clip()

    # draw pixbuf
    Gdk.cairo_set_source_pixbuf(ctx, pixbuf, 0, 0)
    ctx.paint()

    # convert to texture
    rounded_pixbuf = Gdk.pixbuf_get_from_surface(surface, 0, 0, canvas_width, canvas_height)
    texture = Gdk.Texture.new_for_pixbuf(rounded_pixbuf)

    # cache to disk for future launches
    os.makedirs(ROUNDED_ART_CACHE_DIR, exist_ok=True)
    rounded_pixbuf.savev(cache_path, "png", [], [])

    return texture


def pixbuf_cover(filename: str, width: int, height: int) -> GdkPixbuf.Pixbuf:
    """Loads and center-crops an image to exactly fill a width x height
    box"""
    pixbuf = GdkPixbuf.Pixbuf.new_from_file(filename)
    src_w, src_h = pixbuf.get_width(), pixbuf.get_height()
    scale = max(width / src_w, height / src_h)
    scaled_w, scaled_h = round(src_w * scale), round(src_h * scale)
    scaled = pixbuf.scale_simple(scaled_w, scaled_h, GdkPixbuf.InterpType.HYPER)
    x_off = round((scaled_w - width) / 2)
    y_off = round((scaled_h - height) / 2)
    return scaled.new_subpixbuf(x_off, y_off, width, height)


def rounded_rect_path(ctx: cairo.Context, x: float, y: float, width: float, height: float, radius: float) -> None:
    """Traces a rounded-rectangle path on the context (caller fills/clips/
    strokes it) - shared primitive for the socials story cards' card
    backgrounds and progress bars."""
    radius = min(radius, width / 2, height / 2)
    ctx.new_sub_path()
    ctx.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
    ctx.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
    ctx.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
    ctx.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def draw_rounded_pixbuf(ctx: cairo.Context, pixbuf: GdkPixbuf.Pixbuf, x: float, y: float, radius: float = 0) -> None:
    """Draws a (optionally rounded-corner) pixbuf directly onto a cairo
    context at the given position, for use in custom-drawn canvases
    (e.g. the socials story cards) rather than as a separate widget."""
    width, height = pixbuf.get_width(), pixbuf.get_height()
    ctx.save()
    if radius > 0:
        ctx.new_sub_path()
        ctx.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
        ctx.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
        ctx.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
        ctx.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
        ctx.close_path()
        ctx.clip()
    Gdk.cairo_set_source_pixbuf(ctx, pixbuf, x, y)
    ctx.paint()
    ctx.restore()


def texture_from_surface(surface: cairo.ImageSurface) -> Gdk.Texture:
    """Converts a cairo ImageSurface into a Gdk.Texture for display in a
    Gtk.Picture."""
    pixbuf = Gdk.pixbuf_get_from_surface(surface, 0, 0, surface.get_width(), surface.get_height())
    return Gdk.Texture.new_for_pixbuf(pixbuf)


def widget_to_png(widget: Gtk.Widget, path: str) -> None:
    """Renders the given (already-realized/mapped) widget to a PNG file."""
    width = widget.get_width()
    height = widget.get_height()

    paintable = Gtk.WidgetPaintable.new(widget)
    snapshot = Gtk.Snapshot.new()
    paintable.snapshot(snapshot, width, height)
    node = snapshot.to_node()

    renderer = widget.get_native().get_renderer()
    texture = renderer.render_texture(node, None)
    texture.save_to_png(path)


def widget_to_png_bytes(widget: Gtk.Widget) -> bytes:
    """Renders the given (already-realized/mapped) widget to PNG bytes"""
    width = widget.get_width()
    height = widget.get_height()

    paintable = Gtk.WidgetPaintable.new(widget)
    snapshot = Gtk.Snapshot.new()
    paintable.snapshot(snapshot, width, height)
    node = snapshot.to_node()

    renderer = widget.get_native().get_renderer()
    texture = renderer.render_texture(node, None)
    return bytes(texture.save_to_png_bytes().get_data())
