# RipForge

Automated disc ripping & encoding for macOS with Plex-native naming and TMDb metadata.

**MakeMKV → HandBrake → Plex-ready** in one click.

## Features
- Chains MakeMKV ripping with HandBrake encoding automatically
- TMDb integration for proper movie/TV episode naming
- Plex folder structure with extras sorted into Behind The Scenes, Deleted Scenes, etc.
- Multiple encode presets (H.264/H.265, MKV/MP4)
- Native resolution preserved — no downscaling
- Progress tracking with speed and ETA
- Dark UI built with Python/tkinter

## Requirements
- macOS 10.15+
- Python 3 (Homebrew: `brew install python3`)
- [MakeMKV](https://makemkv.com) (provides `makemkvcon` CLI)
- [HandBrakeCLI](https://handbrake.fr/downloads2.php) (`brew install handbrake`)
- [TMDb API key](https://www.themoviedb.org/settings/api) (free, optional but recommended)

## Install
```bash
python3 build_app.py
```
This creates **RipForge.app** on your Desktop. Double-click to launch.

## Plex Output Structure
Movies:  Movie Name (2024)/Movie Name (2024).mkv
Movie Name (2024)/Behind The Scenes/making_of.mkv
TV:      Show Name/Season 01/Show Name - S01E01 - Pilot.mkv
Show Name/Featurettes/bonus_feature.mkv
## License
Personal use only.
