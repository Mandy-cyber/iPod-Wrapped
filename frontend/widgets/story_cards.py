"""Renders the "socials" format visual-mode cards: fixed-resolution,
phone-story-shaped (9:16) images drawn directly with Cairo/Pango so they
export at full quality independent of anything shown on screen."""
import itertools
import math
import os
import random
import cairo
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Pango, PangoCairo
from typing import List, Optional

from .rounded_art import pixbuf_cover, draw_rounded_pixbuf, rounded_rect_path
from ..constants import (
    STORY_WIDTH, STORY_HEIGHT, STORY_PADDING, STORY_HERO_HEIGHT,
    STORY_COLLAGE_TILE_COUNT, STORY_COLLAGE_TILE_MIN, STORY_COLLAGE_TILE_MAX,
    STORY_TITLE_FONT, STORY_TITLE_GAP, STORY_ROW_GAP, STORY_CARD_RADIUS, STORY_CARD_FILL_ALPHA,
    STORY_GRADIENT_LIGHT_FACTOR, STORY_GRADIENT_DARK_FACTOR, STORY_BADGE_RADIUS, STORY_BADGE_FONT,
    STORY_BADGE_OFFSET, STORY_LINE_GAP,
    STORY_BADGE_ART_GAP, STORY_ART_MAX_SIZE, STORY_ART_HEIGHT_RATIO, STORY_ART_RADIUS,
    STORY_ART_TEXT_GAP, STORY_TEXT_STAT_GAP, STORY_NAME_FONT, STORY_ARTIST_FONT,
    STORY_STAT_VALUE_FONT, STORY_STAT_LABEL_FONT, STORY_STAT_WIDTH, STORY_STAT_MARGIN,
    STORY_BAR_HEIGHT, STORY_BAR_TRACK_ALPHA, STORY_BAR_MIN_FRACTION,
    STORY_HERO_FADE_HEIGHT, STORY_SUMMARY_TITLE_FONT, STORY_SUMMARY_HEADING_FONT,
    STORY_SUMMARY_LIST_FONT, STORY_SUMMARY_STAT_LABEL_FONT, STORY_SUMMARY_MINUTES_FONT,
    STORY_SUMMARY_GENRE_FONT, STORY_SUMMARY_COLUMN_GAP,
    STORY_COLLAGE_TILE_RADIUS, STORY_COLLAGE_DARKEN_ALPHA, STORY_COLLAGE_NUMBER_FONT, STORY_COLLAGE_LABEL_FONT,
    STORY_COLLAGE_BLOCK_GAP,
)

WHITE = (1, 1, 1)
DARK_TEXT = (0.106, 0.106, 0.118)  # #1b1b1e
DARK_BG = (0.078, 0.078, 0.086)


def resolve_entry_art(entry: dict, fallback_paths: List[str], used_paths: Optional[set] = None) -> Optional[str]:
    """Returns a usable art path for this entry: its own art if it exists
    on disk, otherwise the least-recently-used other art path from the
    given result set - so a run of entries lacking their own art spreads
    across whatever's available instead of all repeating the same one.
    Only truly repeats once every option has been used at least once."""
    path = entry.get('album_art')
    if path and os.path.exists(path):
        if used_paths is not None:
            used_paths.add(path)
        return path

    if not fallback_paths:
        return None

    if used_paths is not None:
        for candidate in fallback_paths:
            if candidate not in used_paths:
                used_paths.add(candidate)
                return candidate

    chosen = fallback_paths[0]
    if used_paths is not None:
        used_paths.add(chosen)
    return chosen


def collect_art_paths(results: dict, categories: Optional[List[str]] = None) -> List[str]:
    """Collects every distinct, existing art path across the given
    categories (default: all) of a stats result set."""
    categories = categories or ['artists', 'albums', 'songs', 'genres']
    paths = []
    for category in categories:
        for entry in results['data'].get(f'top_{category}', []):
            path = entry.get('album_art')
            if path and os.path.exists(path) and path not in paths:
                paths.append(path)
    return paths


def collect_collage_art_paths(results: dict, min_count: int) -> List[str]:
    """Collects art for the minutes-listened collage: top albums + top
    artists first (the intended look), then tops up with songs/genres art
    if that alone doesn't give enough distinct images for real variety."""
    paths = collect_art_paths(results, ['albums', 'artists'])
    if len(paths) < min_count:
        for path in collect_art_paths(results, ['songs', 'genres']):
            if path not in paths:
                paths.append(path)
    return paths


def _layout(ctx: cairo.Context, text: str, font: str, width: int, align=Pango.Alignment.LEFT,
            lines: Optional[int] = None) -> Pango.Layout:
    layout = PangoCairo.create_layout(ctx)
    layout.set_font_description(Pango.FontDescription.from_string(font))
    layout.set_width(Pango.SCALE * width)
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    if lines is not None:
        layout.set_height(-lines)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
    else:
        layout.set_ellipsize(Pango.EllipsizeMode.NONE)
    layout.set_alignment(align)
    layout.set_text(text, -1)
    return layout


def _draw_text(ctx: cairo.Context, text: str, x: int, y: int, width: int, font: str,
                color=WHITE, align=Pango.Alignment.LEFT, lines: Optional[int] = None) -> int:
    """Draws wrapped text at (x, y) and returns the pixel height it used."""
    layout = _layout(ctx, text, font, width, align, lines)
    ctx.save()
    ctx.set_source_rgb(*color)
    ctx.move_to(x, y)
    PangoCairo.show_layout(ctx, layout)
    ctx.restore()
    return layout.get_pixel_size().height


def _text_height(ctx: cairo.Context, text: str, font: str, width: int) -> int:
    return _layout(ctx, text, font, width).get_pixel_size().height


def _shade(rgb, factor: float):
    """Lightens (factor > 1) or darkens (factor < 1) an (r, g, b) tuple."""
    return tuple(min(1, max(0, c * factor)) for c in rgb)


def _new_surface() -> cairo.ImageSurface:
    return cairo.ImageSurface(cairo.FORMAT_ARGB32, STORY_WIDTH, STORY_HEIGHT)


def _hex_to_rgb(hex_color: str):
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4))


def render_category_story(
    title: str, entries: List[dict], entry_key: str, category: str,
    accent_hex: str, fallback_art_paths: List[str]
) -> cairo.ImageSurface:
    """Renders one category (Top Artists/Albums/Songs/Genres) as a
    phone-story-sized card: a diagonal gradient background, one rounded
    "glass" card per entry with a medal-style rank badge and large art,
    and a progress bar (flush with the art's bottom edge) showing each
    entry's size relative to the top one."""
    surface = _new_surface()
    ctx = cairo.Context(surface)

    accent = _hex_to_rgb(accent_hex)
    gradient = cairo.LinearGradient(0, 0, STORY_WIDTH, STORY_HEIGHT)
    gradient.add_color_stop_rgb(0, *_shade(accent, STORY_GRADIENT_LIGHT_FACTOR))
    gradient.add_color_stop_rgb(1, *_shade(accent, STORY_GRADIENT_DARK_FACTOR))
    ctx.set_source(gradient)
    ctx.paint()

    x = STORY_PADDING
    content_w = STORY_WIDTH - STORY_PADDING * 2
    y = STORY_PADDING

    title_h = _draw_text(ctx, title, x, y, content_w, STORY_TITLE_FONT, color=DARK_TEXT)
    y += title_h + STORY_TITLE_GAP

    n = max(len(entries), 1)
    available_h = STORY_HEIGHT - y - STORY_PADDING
    row_h = (available_h - STORY_ROW_GAP * (n - 1)) / n
    art_size = min(STORY_ART_MAX_SIZE, round(row_h * STORY_ART_HEIGHT_RATIO))

    if category == 'songs':
        stat_key, stat_label_one, stat_label_many = 'total_plays', 'PLAY', 'PLAYS'
    else:
        stat_key, stat_label_one, stat_label_many = 'total_elapsed_mins', 'MINUTE', 'MINUTES'

    max_stat = max((e.get(stat_key, 0) for e in entries), default=0) or 1
    min_stat = min((e.get(stat_key, 0) for e in entries), default=0)
    min_frac = min_stat / max_stat

    used_art_paths = set()

    stat_x = STORY_WIDTH - STORY_PADDING - STORY_STAT_MARGIN - STORY_STAT_WIDTH
    badge_center_x = x + STORY_BADGE_OFFSET

    for i, entry in enumerate(entries, start=1):
        row_top = y + (i - 1) * (row_h + STORY_ROW_GAP)
        row_center = row_top + row_h / 2

        rounded_rect_path(ctx, x, row_top, content_w, row_h, STORY_CARD_RADIUS)
        ctx.set_source_rgba(1, 1, 1, STORY_CARD_FILL_ALPHA)
        ctx.fill()

        ctx.arc(badge_center_x, row_center, STORY_BADGE_RADIUS, 0, 2 * math.pi)
        ctx.set_source_rgb(*DARK_TEXT)
        ctx.fill()
        rank_h = _text_height(ctx, str(i), STORY_BADGE_FONT, STORY_BADGE_RADIUS * 2)
        _draw_text(ctx, str(i), badge_center_x - STORY_BADGE_RADIUS, row_center - rank_h / 2,
                   STORY_BADGE_RADIUS * 2, STORY_BADGE_FONT, color=WHITE, align=Pango.Alignment.CENTER)

        art_x = badge_center_x + STORY_BADGE_RADIUS + STORY_BADGE_ART_GAP
        art_top = row_center - art_size / 2
        art_path = resolve_entry_art(entry, fallback_art_paths, used_art_paths)
        if art_path:
            pixbuf = pixbuf_cover(art_path, art_size, art_size)
            draw_rounded_pixbuf(ctx, pixbuf, art_x, art_top, radius=STORY_ART_RADIUS)

        text_x = art_x + art_size + STORY_ART_TEXT_GAP
        text_w = stat_x - text_x - STORY_TEXT_STAT_GAP

        name = str(entry.get(entry_key, ''))
        name_h = _draw_text(ctx, name, text_x, art_top, text_w, STORY_NAME_FONT, color=DARK_TEXT, lines=2)
        if category in ('songs', 'albums'):
            _draw_text(ctx, entry.get('artist', ''), text_x, art_top + name_h + STORY_LINE_GAP, text_w,
                       STORY_ARTIST_FONT, color=_shade(DARK_TEXT, 1.6), lines=1)

        stat_value = entry.get(stat_key, 0)
        stat_label = stat_label_one if stat_value == 1 else stat_label_many
        stat_value_h = _text_height(ctx, f"{stat_value:,}", STORY_STAT_VALUE_FONT, STORY_STAT_WIDTH)
        stat_label_h = _text_height(ctx, stat_label, STORY_STAT_LABEL_FONT, STORY_STAT_WIDTH)
        stat_block_top = row_center - (stat_value_h + STORY_LINE_GAP + stat_label_h) / 2
        mins_h = _draw_text(ctx, f"{stat_value:,}", stat_x, stat_block_top, STORY_STAT_WIDTH,
                            STORY_STAT_VALUE_FONT, color=DARK_TEXT, align=Pango.Alignment.RIGHT)
        _draw_text(ctx, stat_label, stat_x, stat_block_top + mins_h + STORY_LINE_GAP, STORY_STAT_WIDTH,
                   STORY_STAT_LABEL_FONT, color=_shade(DARK_TEXT, 2.3), align=Pango.Alignment.RIGHT)

        # bar rescaled so the smallest entry still reads as a visible sliver,
        # not just ~full like every entry would at a literal 0-based scale
        bar_w_max = (stat_x + STORY_STAT_WIDTH) - text_x
        bar_y = art_top + art_size - STORY_BAR_HEIGHT
        frac = stat_value / max_stat
        normalized = (frac - min_frac) / max(1e-6, 1 - min_frac) if min_frac < 1 else 1
        scaled_frac = STORY_BAR_MIN_FRACTION + (1 - STORY_BAR_MIN_FRACTION) * normalized

        rounded_rect_path(ctx, text_x, bar_y, bar_w_max, STORY_BAR_HEIGHT, STORY_BAR_HEIGHT / 2)
        ctx.set_source_rgba(*DARK_TEXT, STORY_BAR_TRACK_ALPHA)
        ctx.fill()
        rounded_rect_path(ctx, text_x, bar_y, max(STORY_BAR_HEIGHT, bar_w_max * scaled_frac),
                          STORY_BAR_HEIGHT, STORY_BAR_HEIGHT / 2)
        ctx.set_source_rgb(*DARK_TEXT)
        ctx.fill()

    return surface


def render_summary_story(results: dict, hero_art_path: Optional[str], wrapped_title: str) -> cairo.ImageSurface:
    """Renders the combined "wrapped card" summary story: a hero photo of
    the #1 artist, top artists/songs lists, minutes listened, and top
    genre - modeled on a Spotify-Wrapped-style share card."""
    surface = _new_surface()
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(*DARK_BG)
    ctx.paint()

    if hero_art_path and os.path.exists(hero_art_path):
        pixbuf = pixbuf_cover(hero_art_path, STORY_WIDTH, STORY_HERO_HEIGHT)
        draw_rounded_pixbuf(ctx, pixbuf, 0, 0)

    # gradient fade at the bottom of the hero into the background color,
    # so the title text stays legible over any photo
    gradient = cairo.LinearGradient(0, STORY_HERO_HEIGHT - STORY_HERO_FADE_HEIGHT, 0, STORY_HERO_HEIGHT)
    gradient.add_color_stop_rgba(0, *DARK_BG, 0)
    gradient.add_color_stop_rgba(1, *DARK_BG, 1)
    ctx.set_source(gradient)
    ctx.rectangle(0, STORY_HERO_HEIGHT - STORY_HERO_FADE_HEIGHT, STORY_WIDTH, STORY_HERO_FADE_HEIGHT)
    ctx.fill()

    title = wrapped_title.strip() or "My iPod Wrapped"
    x = STORY_PADDING
    content_w = STORY_WIDTH - STORY_PADDING * 2
    _draw_text(ctx, title, x, STORY_HERO_HEIGHT - 130, content_w, STORY_SUMMARY_TITLE_FONT, color=WHITE)

    # two columns: top artists / top songs
    y = STORY_HERO_HEIGHT + 60
    col_w = (content_w - STORY_SUMMARY_COLUMN_GAP) / 2
    col2_x = x + col_w + STORY_SUMMARY_COLUMN_GAP

    def draw_list(column_x, heading, items, name_key):
        cy = y
        cy += _draw_text(ctx, heading, column_x, cy, col_w, STORY_SUMMARY_HEADING_FONT, color=WHITE) + 24
        for i, item in enumerate(items[:5], start=1):
            line = f"{i}  {item.get(name_key, '')}"
            cy += _draw_text(ctx, line, column_x, cy, col_w, STORY_SUMMARY_LIST_FONT, color=WHITE) + 14
        return cy

    bottom1 = draw_list(x, "Top Artists", results['data'].get('top_artists', []), 'artist')
    bottom2 = draw_list(col2_x, "Top Songs", results['data'].get('top_songs', []), 'song')

    # bottom stats row
    stats_y = max(bottom1, bottom2) + 60
    total_mins = results['data'].get('total_listened_mins', 0)
    _draw_text(ctx, "Minutes Listened", x, stats_y, col_w, STORY_SUMMARY_STAT_LABEL_FONT, color=WHITE)
    _draw_text(ctx, f"{total_mins:,}", x, stats_y + 46, col_w, STORY_SUMMARY_MINUTES_FONT, color=WHITE)

    top_genres = results['data'].get('top_genres', [])
    top_genre = top_genres[0].get('genre', '—') if top_genres else '—'
    _draw_text(ctx, "Top Genre", col2_x, stats_y, col_w, STORY_SUMMARY_STAT_LABEL_FONT, color=WHITE)
    _draw_text(ctx, top_genre, col2_x, stats_y + 46, col_w, STORY_SUMMARY_GENRE_FONT, color=WHITE)

    return surface


def render_minutes_collage_story(total_mins: int, art_paths: List[str]) -> cairo.ImageSurface:
    """Renders a collage of top album/artist art scattered behind the
    total-minutes-listened number, like a photo-grid share card."""
    surface = _new_surface()
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(*DARK_BG)
    ctx.paint()

    if art_paths:
        rng = random.Random(42)  # deterministic layout across regenerations

        # cycle a shuffled pool so every image is used once before any repeat
        shuffled_pool = list(art_paths)
        rng.shuffle(shuffled_pool)
        pool_cycle = itertools.cycle(shuffled_pool)

        for _ in range(STORY_COLLAGE_TILE_COUNT):
            size = rng.randint(STORY_COLLAGE_TILE_MIN, STORY_COLLAGE_TILE_MAX)
            tile_x = rng.randint(-size // 4, STORY_WIDTH - size + size // 4)
            tile_y = rng.randint(-size // 4, STORY_HEIGHT - size + size // 4)
            path = next(pool_cycle)
            pixbuf = pixbuf_cover(path, size, size)
            draw_rounded_pixbuf(ctx, pixbuf, tile_x, tile_y, radius=STORY_COLLAGE_TILE_RADIUS)

    # darken for text legibility
    ctx.set_source_rgba(*DARK_BG, STORY_COLLAGE_DARKEN_ALPHA)
    ctx.rectangle(0, 0, STORY_WIDTH, STORY_HEIGHT)
    ctx.fill()

    number_text = f"{total_mins:,}"
    content_w = STORY_WIDTH - STORY_PADDING * 2
    number_h = _text_height(ctx, number_text, STORY_COLLAGE_NUMBER_FONT, content_w)
    label_h = _text_height(ctx, "MINUTES LISTENED", STORY_COLLAGE_LABEL_FONT, content_w)
    block_h = number_h + STORY_COLLAGE_BLOCK_GAP + label_h
    top = (STORY_HEIGHT - block_h) / 2

    top += _draw_text(
        ctx, number_text, STORY_PADDING, top, content_w,
        STORY_COLLAGE_NUMBER_FONT, color=WHITE, align=Pango.Alignment.CENTER
    ) + STORY_COLLAGE_BLOCK_GAP
    _draw_text(
        ctx, "MINUTES LISTENED", STORY_PADDING, top, content_w,
        STORY_COLLAGE_LABEL_FONT, color=WHITE, align=Pango.Alignment.CENTER
    )

    return surface
