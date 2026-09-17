# iPod-Wrapped (remade bc the old one was jank lol)

## Things to address
> work in progress lol

### Genres Page
- [ ] On start, the right pane should be more expanded.
- [ ] On-click of a song in the right pane, show the song stats
- [ ] On hover of a song show the full name (important bc sometimes the text gets cut off)
- [ ] Add toolbar to page with search (genre name search) and option to 'Add Genre', 'Delete Genre', or 'Edit Genre'

### Albums Page
- [ ] Add title to top of page below the toolbar e.g. "Your Library" or something
- [ ] On hover of an album show the full album name (especially important bc text can get cut off). Same with artist name
- [ ] The 'Info' field on the album info page should wrap if too long. Staying vertically in-line with the first line of the info text. Same for 'Genres' field. If the album name or artist name is too long show the full thing via hover.
- [ ] The edit genres pop-up has way too much padding on the bottom depending on the screen size.
- [ ] The edit genres pop-up looks and feels too crowded on a small screen
- [ ] The edit genres pop-up genre should show on click of the icon or anywhere on the genres line.
- [ ] The songs table under the album metadata should expand width-wise based on screen size so it is always in-line with the start of the album metadata container, and in-line with the end of that container
- [ ] The title column of the songs table should take up the most time. Other column names can be wrapped or maybe actually just '...' and shown on hover
- [ ] If a song title is too long still, show the full thing on hover.
- [ ] On page scroll the whole page should scroll. The album metadata at the top should not be sticky. Only the table header row. But it should still be sticky on the songs page.
- [ ] Albums should be paginated on the Albums page with the option to show All as well

### Songs Page
- [ ] Needs a complete redesign lol. Not happy with this current setup at ALL

### Wrapped Page
- [ ] Add back visual mode with complete redesign. Two additional considerations also:
  - [ ] Users should be able to change the colors of the backgrounds
  - [ ] The same cover art should not show multiple times on the same visual screen
- [ ] Exporting & Copying
  - [x] Should have the ability to copy nerd mode json to clipboard
  - [x] Should have ability to export nerd mode json to `.json` file
  - [ ] Should have ability to save one, selected, or all, of the visual mode pics (supported formats TBD)
- [x] Should have ability to zoom-in/zoom-out of nerd mode json
- [x] Date range should have option to quickly select This Week/This Month/This Year
- [x] Total_listening_time stat should be closer to the top of the nerd mode json
- [x] (MAJOR PRIORITY) Need to do research on how best to actually calculate the stats. Like what is an accurate 'top <x>' calculated from, etc.
- [x] Small link above the 'Generate' button saying 'How is this calculated?', opens a pop-up explaining the above calculations

### Settings Page
- [ ] Complete redesign, it is so ugly :sob:
- [ ] Settings should also have tabs (tabs shown on left-side vertically)
  - [ ] Credentials/Secrets page
  - [ ] Advanced settings page
  - [ ] (TBD)
     
## Playlists Page
- [ ] Needs to exist lol...
- [ ] Ability to add/edit/delete playlists
- [ ] Add entire albums or other playlists into another playlist
- [ ] Add an individual song into another playlist
- [ ] Sync generated playlist with your rockbox device (i.e. send the `.m3u8` file to the Playlists folder)
- [ ] Auto-generate playlists with songs from your wrapped (?)
- [ ] More TBD

### Toolbar
- [ ] When toolbar is collapsed because of screen size there should be text next to the icon like "Filter/Sort/Search"
- [ ] When toolbar is collapsed, the popup should fit within the screen of the app and not extend outside of the app. Especially important for when i put this on a very tiny screen in full-screen mode.
- [ ] When tested on a touchscreen only device, the popup never collapses even when you click outside of it or something else

### Misc
- [ ] Ability to upload a `.png` or `.jpg` for a missing album cover
- [ ] Header bar page names should collapse into burger icon or something when page gets too small (i.e. need it to be mobile responsive vaguely)
