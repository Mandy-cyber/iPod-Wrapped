import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gsk', '4.0')
from gi.repository import Gtk, Gsk, Graphene

class EqualGridLayout(Gtk.LayoutManager):
    """Arranges children into a fixed rows x cols grid, giving every cell
    an equal share of whatever size the widget is allocated."""

    def __init__(self, rows: int, cols: int, spacing: int):
        super().__init__()
        self._rows = rows
        self._cols = cols
        self._spacing = spacing

    def do_get_request_mode(self, widget):
        # without this, do_measure(VERTICAL) always gets for_size=-1,
        # under-reporting cell height for children with wrapping text
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        children = self._children(widget)
        if not children:
            return (0, 0, -1, -1)

        if orientation == Gtk.Orientation.HORIZONTAL:
            cell_min = max(child.measure(Gtk.Orientation.HORIZONTAL, -1).minimum for child in children)
            total = cell_min * self._cols + self._spacing * (self._cols - 1)
            return (total, total, -1, -1)

        # vertical: measure each child's minimum height at its actual cell width
        cell_width = -1
        if for_size > 0:
            cell_width = max(0, int((for_size - self._spacing * (self._cols - 1)) / self._cols))
        cell_min = max(child.measure(Gtk.Orientation.VERTICAL, cell_width).minimum for child in children)
        total = cell_min * self._rows + self._spacing * (self._rows - 1)
        return (total, total, -1, -1)

    def do_allocate(self, widget, width, height, baseline):
        children = self._children(widget)
        if not children:
            return

        cell_w = (width - self._spacing * (self._cols - 1)) / self._cols
        cell_h = (height - self._spacing * (self._rows - 1)) / self._rows

        for i, child in enumerate(children):
            row, col = divmod(i, self._cols)
            x = col * (cell_w + self._spacing)
            y = row * (cell_h + self._spacing)
            transform = Gsk.Transform.new().translate(Graphene.Point().init(x, y))
            child.allocate(round(cell_w), round(cell_h), baseline, transform)

    def _children(self, widget):
        children = []
        child = widget.get_first_child()
        while child is not None:
            if child.get_visible():
                children.append(child)
            child = child.get_next_sibling()
        return children


class EqualGrid(Gtk.Widget):
    """A widget that lays its children out into a fixed rows x cols grid
    of equal-sized cells, filling whatever space it's given."""

    __gtype_name__ = 'EqualGrid'

    def __init__(self, rows: int, cols: int, spacing: int = 12):
        super().__init__()
        self.set_layout_manager(EqualGridLayout(rows, cols, spacing))
        self.set_hexpand(True)
        self.set_vexpand(True)

    def add_child(self, child: Gtk.Widget) -> None:
        child.set_parent(self)

    def do_dispose(self):
        child = self.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            child.unparent()
            child = next_child
        Gtk.Widget.do_dispose(self)


class StoryRowLayout(Gtk.LayoutManager):
    """Lays children out left-to-right, each sized to a fixed aspect ratio
    so every story preview stays exactly phone-shaped and they all grow/shrink
    together as the window resizes."""

    def __init__(self, ratio: float, min_height: int, max_height: int, spacing: int):
        super().__init__()
        self._ratio = ratio
        self._min_height = min_height
        self._max_height = max_height
        self._spacing = spacing

    def do_get_request_mode(self, widget):
        return Gtk.SizeRequestMode.WIDTH_FOR_HEIGHT

    def do_measure(self, widget, orientation, for_size):
        children = self._children(widget)
        n = len(children)
        if orientation == Gtk.Orientation.VERTICAL:
            return (self._min_height, self._min_height, -1, -1)

        height = for_size if for_size and for_size > 0 else self._min_height
        height = max(self._min_height, min(height, self._max_height))
        w_each = round(height * self._ratio)
        total = n * w_each + self._spacing * max(0, n - 1)
        return (total, total, -1, -1)

    def do_allocate(self, widget, width, height, baseline):
        children = self._children(widget)
        if not children:
            return

        target_h = max(self._min_height, min(height, self._max_height))
        target_w = round(target_h * self._ratio)
        y_offset = (height - target_h) / 2

        x = 0.0
        for child in children:
            transform = Gsk.Transform.new().translate(Graphene.Point().init(x, y_offset))
            child.allocate(round(target_w), round(target_h), baseline, transform)
            x += target_w + self._spacing

    def _children(self, widget):
        children = []
        child = widget.get_first_child()
        while child is not None:
            if child.get_visible():
                children.append(child)
            child = child.get_next_sibling()
        return children


class StoryRow(Gtk.Widget):
    """A horizontal row of fixed-aspect-ratio (phone-story-shaped) items
    that scale together with however much height they're given."""

    __gtype_name__ = 'StoryRow'

    def __init__(self, ratio: float, min_height: int, max_height: int, spacing: int = 16):
        super().__init__()
        self.set_layout_manager(StoryRowLayout(ratio, min_height, max_height, spacing))
        self.set_vexpand(True)

    def add_child(self, child: Gtk.Widget) -> None:
        child.set_parent(self)

    def do_dispose(self):
        child = self.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            child.unparent()
            child = next_child
        Gtk.Widget.do_dispose(self)
