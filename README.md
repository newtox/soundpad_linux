# Soundpad_Linux

A soundboard for Linux and an alternative to Soundpad. It plays sounds through a virtual microphone that also carries your real microphone (e.g. EasyEffects), so others in Discord, TeamSpeak or your game hear both. Existing Soundpad sound lists (`.spl`) can be imported directly.

> **Linux only.** The virtual microphone is built on PipeWire/PulseAudio. On Windows, use the original [Soundpad](https://store.steampowered.com/app/629520/Soundpad/).
>
> Unofficial project, not affiliated with Soundpad or Leppsoft.

![Screenshot](docs/screenshot.png)

## Features

- Sound list with number, title, category, duration and play count, plus search and sorting
- Categories with custom colors and icons: an emoji or your own image (PNG, JPG, SVG, WebP, GIF, BMP, ICO). Drag sounds onto a category to move them
- Import of Soundpad `.spl` files including categories and play counts. Windows paths (`C:\…`) are matched to files in a Linux folder by file name
- Export of the whole list or a single category as `.spl`, with categories, colors, icons and play counts
- **Backups**: one zip file with the list, categories, settings and all sound files, e.g. to move to another PC
- Add sounds as files, whole folders or via drag and drop
- Renaming a sound renames its file too; right-click → *Delete from disk* moves the file to the trash and removes the entry
- Two audio modes: a virtual microphone **Soundpad_Linux-Mic** (your microphone + sounds), or injecting sounds straight into your existing microphone without creating a new device (experimental)
- Separate volume for others and for yourself, optional self-monitoring on any output device
- "Play only for me" to preview sounds
- **Recording**: capture whatever plays on an output (e.g. a YouTube video), a microphone or a single app and save it as MP3, OGG or WAV, straight into your sound list
- Command line control for global hotkeys (works on Wayland too)
- Dark, light and system theme
- English and German interface
- Tray icon (optionally minimize to tray on close)
- **Updates itself**: the AppImage finds new releases and installs them with one click

## Requirements

- Linux (Windows and macOS are not supported) with PipeWire (incl. `pipewire-pulse`) or PulseAudio
- `ffmpeg`/`ffprobe` and `pactl`/`pacat` (package `pulseaudio-utils`)
- for inject mode: `pw-dump`, `pw-link`, `pw-cat` (package `pipewire-utils`, PipeWire only)
- Python ≥ 3.10 with PySide6 – only when not using the AppImage

These audio tools are part of most desktop installations. If something is missing, the app tells you on startup. On Fedora/Nobara:

```bash
sudo dnf install ffmpeg pulseaudio-utils pipewire-utils
```

## Installation

### AppImage (recommended)

1. Download `Soundpad_Linux-<version>-x86_64.AppImage` from the [latest release](https://github.com/newtox/soundpad_linux/releases/latest)
2. Make it executable and start it:

```bash
chmod +x Soundpad_Linux-*-x86_64.AppImage
./Soundpad_Linux-*-x86_64.AppImage
```

Or right-click the file → *Properties → Permissions → Is executable*, then double-click it.

On first start the app offers to add itself to your application menu (also available under *File → Add to application menu*). Python and Qt are bundled; only the audio tools listed under [Requirements](#requirements) come from your system.

Tip: rename the file to `Soundpad_Linux.AppImage` and keep it in a fixed place such as `~/Applications`. Then the menu entry and your hotkeys keep working when you replace it with a newer version.

### Install script (Fedora/Nobara)

1. Download `soundpad_linux-<version>.tar.gz` from the [latest release](https://github.com/newtox/soundpad_linux/releases/latest)
2. Extract it and run the installer:

```bash
tar xzf soundpad_linux-*.tar.gz
cd soundpad_linux-*/
./install.sh
```

### From the repository

```bash
git clone https://github.com/newtox/soundpad_linux.git
cd soundpad_linux
./install.sh
```

The script installs missing packages with `dnf`, copies the program to `~/.local/share/soundpad_linux`, creates the `soundpad_linux` command in `~/.local/bin` and adds an entry to your application menu.

To update, run `./install.sh` from a newer release (or after `git pull`). Uninstall with `./install.sh --uninstall`.

On other distributions, install the packages listed under [Requirements](#requirements) first, then run the script.

### pipx

```bash
pipx install git+https://github.com/newtox/soundpad_linux.git
```

### Run without installing

```bash
PYTHONPATH=src python3 -m soundpad_linux
```

## Audio modes

Choose the mode in the *Audio* section of the window.

### Virtual microphone (default)

On startup Soundpad_Linux creates three modules via `pactl`:

```
Microphone (e.g. Easy Effects Source) ──loopback──┐
                                                  ├──> Soundpad_Linux-Mix ──> Soundpad_Linux-Mic  (select in Discord/game)
Sounds (volume "for others") ─────────────────────┘
Sounds (volume "for me") ──> your headphones
```

The modules are removed again when the app quits. Select **Soundpad_Linux-Mic** as the input device in Discord, TeamSpeak or your game, and others will hear you and your sounds.

### Inject into my microphone (experimental)

No new device is created. You keep your usual microphone in Discord (e.g. "Easy Effects Source" or "Default"), and Soundpad_Linux sends each sound directly to every app that is currently recording from the microphone you selected – similar to how Soundpad works on Windows.

Under the hood each sound is played with `pw-cat` without a target and then linked with `pw-link` to the input ports of those apps (found via `pw-dump`). This requires PipeWire. Apps that start recording while a sound is already playing only hear the next sound.

### EasyEffects

Choose "Easy Effects Source" as the microphone. It is picked automatically on first start if EasyEffects is running. If you start EasyEffects after Soundpad_Linux, click **Reconnect**.

### Tips

- Discord's own noise suppression (Krisp) can filter out sound effects. If sounds are cut off or very quiet for others, turn it off in Discord and use EasyEffects for noise reduction instead.
- If nothing arrives, check the status line at the bottom of the window and click **Reconnect**.

## Importing a Soundpad list

1. In Soundpad on Windows: *File → Save sound list as …* (or use your existing `soundlist.spl`)
2. Copy the sound files to Linux or mount your Windows partition
3. In Soundpad_Linux click **Import .spl**, choose the file, then choose the folder that contains your sounds

Files that couldn't be found are shown in red. Use **Find missing** to search more folders, or right-click a sound → *Relink file* to pick a file manually.

## Exporting a list

*File → Export Soundpad list (.spl) …* (Ctrl+E) saves all sounds with their titles, categories, play counts and the colors and icons of the categories. Right-click a category → *Export category …* saves only that category. The file can be imported again in Soundpad_Linux, e.g. on another PC. It uses the same format as Soundpad on Windows.

The `.spl` file stores where the sounds are, not the sound files themselves. Copy the sound folder along with it; on import, Soundpad_Linux finds files that moved by file name.

## Backup

*File → Create backup …* saves everything into one `.zip` file: the sound list with titles, categories and play counts, the colors and icons of the categories, your settings and all sound files.

*File → Restore backup …* reads such a file, copies the sound files into a folder you choose (`~/Music/Soundpad_Linux` by default) and adds the sounds to your list or replaces it. When you replace the list, the settings are restored too and Soundpad_Linux restarts. Device choices (microphone, output) are not part of the backup, because they differ between PCs.

## Recording

*File → Record …* (Ctrl+Shift+R) or **Record** in the toolbar opens the recorder:

1. Choose the **source**:
   - *Everything I hear* – your default output, i.e. everything you hear
   - *Output: …* – everything that plays on that device, e.g. a TuxMeeter or Voicemeeter-style bus
   - *Input: …* – a microphone
   - *App: …* – only that app (e.g. Firefox). The app only shows up while it is playing; click the refresh button to update the list
2. Choose the category, file name and format (MP3, OGG or WAV). The recorder starts with the category that is selected in the main window and saves into the folder where that category's sounds already are, e.g. `Sounds/Memes`. For an empty category, or if you want somewhere else, pick the folder yourself
3. Click **Record**, start the video or sound, then click **Stop**

Silence at the start and end is cut off automatically, so it doesn't matter how long it takes you to press play. The new file is added to the sound list in the chosen category (both can be turned off). `soundpad_linux --record` starts or stops a recording, so you can put it on a hotkey too.

Recording uses `parec` and `ffmpeg`, which you already need for playback.

## Renaming and deleting

Renaming a sound (F2 or right-click → *Rename*) also renames its file, e.g. `Recording 2026-12-14 20-28-54.mp3` becomes `Monte laughs.mp3`. Characters that aren't allowed in file names (such as `/` or `:`) are replaced with `_` in the file name only. If a file with the new name already exists, only the title changes.

*Remove* (Del) only takes the sound off the list. *Delete from disk* (Shift+Del) also deletes the file: it is moved to the trash, so you can restore it from your file manager. On a second drive the trash lives in a `.Trash-<uid>` folder on that drive, just like in Dolphin or Nautilus. If a file can't be moved to the trash, Soundpad_Linux asks whether to delete it permanently.

## Categories

- **New category** in the toolbar or right-click the category list
- Double-click a category (or right-click → *Edit category*) to change its name, color and icon
- *Random* next to the colors or the icons picks a random color or icon
- *Own image …* in the category editor uses any picture as the icon. It is copied to `~/.config/soundpad_linux/icons/`, so the original file can be moved or deleted. Backups include these images
- Drag sounds from the list onto a category to move them, or right-click → *Move to category*
- If your sounds are sorted into folders named like their categories (e.g. `Sounds/Memes`), the file moves along: a sound moved from *Memes* to *Monte* ends up in `Sounds/Monte`, which is created if needed. Renaming a category moves its files into a folder with the new name. Files in folders with other names stay where they are. Turn this off under *View → Move files when changing category*
- New sounds are added to the currently selected category

## Hotkeys

Global hotkeys are set up in your desktop environment. In KDE Plasma go to *System Settings → Keyboard → Shortcuts → Add New → Command or Script* and use:

```bash
soundpad_linux --play 12          # sound no. 12
soundpad_linux --play-title bruh  # by title
soundpad_linux --random           # random sound
soundpad_linux --stop             # stop everything
soundpad_linux --record           # start or stop a recording
```

With the AppImage, use the path to the AppImage instead of `soundpad_linux`, e.g. `/home/you/Apps/Soundpad_Linux-0.3.0-x86_64.AppImage --play 12`.

Right-click a sound → *Copy hotkey command* puts the matching command on your clipboard – including the right path when running as AppImage.

Inside the window: **Enter/double-click** play, **Esc** stop, **F2** rename, **Del** remove, **Shift+Del** delete from disk, **Ctrl+F** search (Enter in the search box plays the first match), **Ctrl+R** random sound, **Ctrl+Shift+R** recorder.

## Updates

The AppImage checks GitHub for a new release a few seconds after it starts. If there is one, it asks whether to install it: Soundpad_Linux downloads the new AppImage, checks it against the release checksum, replaces the old file and restarts. If the file name contains the version, the new file gets the new version in its name and the menu entry is moved to it.

- *Help → Check for updates …* checks right away
- *Help → Check for updates at start* turns the automatic check off
- *Skip this version* hides an update until the next one comes out
- *Help → Show AppImage in file manager* opens the folder the AppImage is in (with the install script: *Show installation folder*)
- Starting a newer version while an older one is running makes the old one quit and the new one take over
- Installed with the install script or pip, Soundpad_Linux only tells you about the new version; update it the same way you installed it

## Language and theme

Switch both under *View*. The default language is English; changing it requires a restart (the app offers to do that for you).

## Files

- Settings, categories and sound list: `~/.config/soundpad_linux/config.json`
- Custom category icons: `~/.config/soundpad_linux/icons/`
- Supported formats: anything ffmpeg can read (mp3, wav, ogg, opus, flac, m4a, …)

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
```

### Releasing a new version

1. Bump `__version__` in `src/soundpad_linux/__init__.py` and commit
2. Tag and push:

```bash
git tag v0.5.0
git push origin v0.5.0
```

GitHub Actions runs the tests, builds the AppImage and the source archive, and publishes the release with generated notes.

To try a build without releasing, start the *Release* workflow manually under *Actions → Release → Run workflow*. The AppImage is then attached to the workflow run as an artifact.

### Building the AppImage locally

```bash
pip install python-appimage
./packaging/build-appimage.sh
```

The result lands in `dist/`. The script bundles Python and PySide6, removes the Qt modules the app doesn't use and packs everything with `appimagetool`.

### Project structure

```
src/soundpad_linux/
├── app.py              entry point and command line
├── constants.py        names, device labels, file formats
├── config.py           loading/saving settings, categories and sound list
├── categories.py       category colors and icons
├── i18n.py             translations
├── locales/            translation files (de.json, …)
├── theme.py            dark/light theme
├── spl.py              Soundpad .spl import, export and file matching
├── backup.py           backup and restore as zip
├── desktop_entry.py    application menu entry for the AppImage
├── audio.py            virtual microphone via pactl (PipeWire/PulseAudio)
├── pwgraph.py          inject mode: reading the PipeWire graph and linking ports
├── player.py           playback via ffmpeg + pacat
├── recorder.py         recording via parec + ffmpeg
├── ipc.py              controlling a running instance (hotkey commands)
├── updater.py          update check and AppImage self-update
├── models.py           table model and filter
├── files.py            renaming sound files and moving them to the trash
├── util.py             helpers
├── resources/          app icon and category emoji (Twemoji)
└── ui/
    ├── main_window.py    main window
    ├── category_dialog.py  category editor
    ├── backup_ui.py      backup and restore dialogs
    ├── record_dialog.py  recorder window
    ├── delegates.py      colored category chips
    ├── emoji.py          drawing the bundled category emoji
    ├── icons.py          SVG icons
    ├── locate.py         show the AppImage or install folder in the file manager
    ├── update.py         update dialog
    └── widgets.py        smaller widgets
```

### Adding a translation

1. Copy `src/soundpad_linux/locales/de.json` to `<code>.json` (e.g. `fr.json`)
2. Set `_language_name` and translate the values. Keep `{placeholders}` unchanged
3. Run `pytest`. It checks that every string is translated and the placeholders match

The new language shows up under *View → Language* automatically.

## Contributing

Bug reports and ideas are welcome as issues. If you want to change something yourself:

1. Fork the repository
2. Create a branch: `git checkout -b feature/your-feature`
3. Commit your changes: `git commit -m 'Add your feature'`
4. Push the branch: `git push origin feature/your-feature`
5. Open a pull request

How to run it locally is described under [Development](#development). For bigger changes, please open an issue first so we can talk about it.

## License

This project is licensed under the **Creative Commons Attribution-NonCommercial-ShareAlike (CC BY-NC-SA)** License.

- **License**: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

By contributing, you agree that your contributions will be licensed under the same license.

The category emoji are from [Twemoji](https://github.com/jdecked/twemoji) (© Twitter, Inc. and other contributors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). They are bundled so they show up even when your system has no emoji font Qt can use.

## Contact

Have questions or found a bug?
- Open an issue on GitHub
- Or reach out to me at [justin.lys26@gmail.com](mailto:justin.lys26@gmail.com)
