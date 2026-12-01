import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gsk', '4.0')
from gi.repository import Gtk, Gsk, Graphene

class SquareLayout(Gtk.LayoutManager):
    """Reports its own height as equal to whatever width it's asked to
    measure for (and vice versa, clamped to [min_size, max_size]), so a
    square child grows continuously with the space it's given."""

    def __init__(self, min_size: int, max_size: int):
        super().__init__()
        self._min_size = min_size
        self._max_size = max_size

    def do_measure(self, widget, orientation, for_size):
        if for_size == -1:
            return (self._min_size, self._min_size, -1, -1)
        size = max(self._min_size, min(for_size, self._max_size))
        return (size, size, -1, -1)

    def do_allocate(self, widget, width, height, baseline):
        child = widget.get_first_child()
        if child is None:
            return

        size = min(width, height, self._max_size)
        transform = Gsk.Transform.new().translate(
            Graphene.Point().init((width - size) / 2, (height - size) / 2)
        )
        child.allocate(size, size, baseline, transform)


class SquareBox(Gtk.Widget):
    """A widget that is always exactly as tall as it is wide (up to
    max_size, beyond which it stays centered rather than growing further)."""

    __gtype_name__ = 'SquareBox'

    def __init__(self, min_size: int, max_size: int, child: Gtk.Widget):
        super().__init__()
        self.set_layout_manager(SquareLayout(min_size, max_size))
        child.set_parent(self)

    def do_dispose(self):
        child = self.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            child.unparent()
            child = next_child
        Gtk.Widget.do_dispose(self)


class ImageTextRowLayout(Gtk.LayoutManager):
    """Places a square image (first child) beside text (second child).
    The image grows with available width up to max_size, but never past
    the point where text would drop below min_text_width - at that point
    the image shrinks instead."""

    def __init__(self, image_min: int, image_max: int, spacing: int, min_text_width: int):
        super().__init__()
        self._image_min = image_min
        self._image_max = image_max
        self._spacing = spacing
        self._min_text_width = min_text_width

    def do_get_request_mode(self, widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        image = widget.get_first_child()
        text = image.get_next_sibling() if image is not None else None
        text_min, text_nat = (0, 0)
        if text is not None:
            text_min, text_nat, _, _ = text.measure(Gtk.Orientation.HORIZONTAL, -1)

        if orientation == Gtk.Orientation.HORIZONTAL:
            minimum = self._image_min + self._spacing + max(text_min, self._min_text_width)
            natural = self._image_max + self._spacing + max(text_nat, self._min_text_width)
            return (minimum, natural, -1, -1)

        # text height measured at its actual width (not unconstrained),
        # so a label that wraps to 2 lines is reported as 2 lines tall
        image_h = 0
        if image is not None:
            _, image_h, _, _ = image.measure(Gtk.Orientation.VERTICAL, self._image_min)
        text_h = 0
        if text is not None:
            if for_size and for_size > 0:
                text_width = max(0, for_size - self._image_min - self._spacing)
            else:
                text_width = -1
            _, text_h, _, _ = text.measure(Gtk.Orientation.VERTICAL, text_width)
        natural = max(image_h, text_h)
        return (natural, natural, -1, -1)

    def do_allocate(self, widget, width, height, baseline):
        image = widget.get_first_child()
        text = image.get_next_sibling() if image is not None else None
        if image is None:
            return

        available_for_image = width - self._spacing - self._min_text_width
        image_size = max(self._image_min, min(self._image_max, available_for_image, height))
        image.allocate(image_size, image_size, baseline, None)

        if text is not None:
            text_x = image_size + self._spacing
            text_width = max(0, width - text_x)
            transform = Gsk.Transform.new().translate(Graphene.Point().init(text_x, 0))
            text.allocate(text_width, height, baseline, transform)


class ImageTextRow(Gtk.Widget):
    """A row with a square, responsively-sized image beside text."""

    __gtype_name__ = 'ImageTextRow'

    def __init__(self, image_min: int, image_max: int, spacing: int, min_text_width: int,
                 image: Gtk.Widget, text: Gtk.Widget):
        super().__init__()
        self.set_layout_manager(ImageTextRowLayout(image_min, image_max, spacing, min_text_width))
        image.set_parent(self)
        text.set_parent(self)

    def do_dispose(self):
        child = self.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            child.unparent()
            child = next_child
        Gtk.Widget.do_dispose(self)
