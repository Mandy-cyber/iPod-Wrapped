"""Frontend-specific constants (UI sizing, etc.)"""

# responsive font scaling (scale-0..scale-8, scale-2 = reference/no class)
SCALE_WIDTH_BREAKPOINTS = [560, 640, 720, 820, 950, 1120, 1350, 1650]
SCALE_TIER_FACTORS = {
    0: 0.85,
    1: 0.92,
    3: 1.12,
    4: 1.28,
    5: 1.48,
    6: 1.72,
    7: 2.00,
    8: 2.30,
}

# album page
ALBUM_ART_TEXTURE_SIZE = 320
ALBUM_ART_MIN_SIZE = 100
ALBUM_ART_MAX_SIZE = 300

# genre page
DEFAULT_GENRE_TAG_SIZE = 80
DEFAULT_GENRE_RIGHT_PANE_WIDTH = 215
DEFAULT_GENRE_HEADER_IMAGE_SIZE = 80
DEFAULT_GENRE_SONG_IMAGE_SIZE = 35

# song info
SONG_INFO_IMAGE_MIN_SIZE = 100
SONG_INFO_IMAGE_MAX_SIZE = 300
SONG_INFO_MIN_TEXT_WIDTH = 180

# media filters + sort options
SORT_OPTIONS = [
    ('default', 'Default'),
    ('alphabetical', 'Alphabetical'),
    ('plays', 'Most Played'),
    ('time', 'Listening Time'),
]

SORT_COLUMN_KEYS = {
    'alphabetical': 'title',
    'plays': 'total_plays',
    'time': 'total_elapsed_ms',
}

# wrapped page
WRAPPED_COLLAPSE_WIDTH = 640

JSON_ZOOM_MIN_PX = 8
JSON_ZOOM_MAX_PX = 24
JSON_ZOOM_BASE_PX = 10
JSON_ZOOM_STEP_PX = 2
