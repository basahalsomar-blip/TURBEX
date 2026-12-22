# TURBEX — Universal Gaming Launcher
**ONE LIBRARY. EVERY GAME.**

TURBEX gathers the games you have installed through Steam, Epic Games, Xbox, GOG Galaxy, Battle.net, Ubisoft Connect, Riot Client, EA app and Rockstar Games into one library. You can also add standalone Windows games and emulated games yourself. Each game is launched through its platform's official method, and TURBEX records how long you really play.

![Home](docs/screenshots/home.png)

## Running from source
Requirements: Windows 10/11 and Python 3.10 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python main.py
```
Options: `--minimized` starts TURBEX in the tray. `--debug` turns on detailed logging.

> **Note:** Windows limits paths to 260 characters by default. If the project folder sits under a very long path, Qt cannot load its DLLs ("Could not load the Qt platform plugin"). Put the project or its `.venv` in a short path, such as `C:\TURBEX`.

## Building the exe and the installer
```powershell
.\build.ps1               # tests + dist\TURBEX\TURBEX.exe + dist\Setup.exe (+ Setup.exe.sha256)
.\build.ps1 -NoInstaller  # only dist\TURBEX\TURBEX.exe
```
Setup.exe needs Inno Setup 6 (`winget install JRSoftware.InnoSetup`). It asks for English or Arabic, installs for all users or only for you, adds a Start menu entry, and registers TURBEX in **Settings → Apps → Installed apps** so it can be uninstalled from there.

## Game Boost (performance profile per game)
Each game has a profile: **Graphics**, **Frames / FPS**, **Balanced**, **Custom**, or **Off**. **Auto** suggests one from the title or category: Call of Duty → Graphics, Forza → Frames. While the game runs, TURBEX applies only documented Windows settings. None of them need administrator rights, and each one is undone:

| Option | How | Undone |
|---|---|---|
| CPU priority | process priority class (High / Above normal) | ends with the game process |
| Power plan | `powercfg /setactive` High/Ultimate performance; on PCs that only have Balanced, the "Best performance" power mode | restored when the last boosted game exits, and also at the next start after a crash |
| Graphics card | `HKCU\Software\Microsoft\DirectX\UserGpuPreferences` = `GpuPreference=2` (same as Settings → Display → Graphics) | the original value is restored |
| Fullscreen optimizations | `AppCompatFlags\Layers` `DISABLEDXMAXIMIZEDWINDOWEDMODE` (same as the exe's Compatibility tab) | the original value is restored, keeping the user's own flags |
| Background apps | closes the process names listed in Settings → Performance | reopened after the game |

TURBEX does not edit game files or in-game graphics settings, and it does not touch anti-cheat.

## Updates (GitHub Releases)
TURBEX checks `https://github.com/basahalsomar-blip/TURBEX/releases/latest` (Settings → Updates, or automatically every 6 hours while it runs). A new version opens a popup showing what's new with an **Update now** button, or a Windows notification when TURBEX is in the tray. It downloads `Setup.exe`, checks it against `Setup.exe.sha256`, and installs it silently. A release with no checksum, or a file that fails the check, is never installed.

To publish a new version:
1. Change `__version__` in `app/version.py` (for example `1.0.2`). Write what's new in `release-notes/v1.0.2.md`, using `<!-- en -->` and `<!-- ar -->` sections. Users see it in the update popup, in their language. Then commit.
2. `git tag v1.0.1` and `git push origin main --tags`.
3. The `release` workflow runs the tests, builds Setup.exe, and publishes the release with both files.

## Tests
```powershell
.\.venv\Scripts\python -m pytest tests -q
```
Each integration has its own test, run against a fake registry and fixture folders (`tests/test_integrations.py`). Other tests cover the DB, de-duplication, search, plugin verification and a full launch with real session tracking.

## Architecture
```
main.py                  entry point
app/                     bootstrap, paths, logging, i18n (en/ar)
core/                    models, VDF parser, registry abstraction, search, covers
database/db.py           SQLite: games, sources, categories/collections, sessions, settings
integrations/            one module per platform + base.Integration contract + catalog
scanner/                 platform scan + scan of user-chosen folders (candidates you confirm)
launcher/launcher.py     unified launching + SessionTracker (psutil)
gamestats/stats.py       statistics (named "gamestats" so it does not shadow Python's statistics module)
plugins/loader.py        external plugins with SHA-256 integrity check + explicit user trust
settings/app_settings.py app settings + start with Windows
themes/theme.py          palettes + QSS
ui/                      main window, pages, dialogs, virtualised grid, Ctrl+K palette
packaging/               PyInstaller spec, Inno Setup script, icon generator
tests/
```

## How each platform is detected and launched
| Platform | Detection (local data only) | Launch |
|---|---|---|
| Steam | `libraryfolders.vdf` + `appmanifest_*.acf` across all libraries and drives; playtime from `localconfig.vdf` | `steam://rungameid/<id>`, or `steam.exe -applaunch <id> <args>` when arguments are set |
| Epic Games | `Manifests\*.item` | `com.epicgames.launcher://apps/<ns>:<item>:<app>?action=launch` |
| Xbox app | `<drive>\XboxGames` (and `.GamingRoot`) + `MicrosoftGame.config`/`appxmanifest.xml` | `shell:AppsFolder\<PFN>!<AppId>` |
| GOG Galaxy | `HKLM\...\GOG.com\Games` | `GalaxyClient.exe /command=runGame`, or the exe directly (DRM-free) |
| Battle.net | Uninstall entries with `--uid=` | `Battle.net.exe --exec="launch <code>"` (codes known for major titles; otherwise the client opens) |
| Ubisoft Connect | `HKLM\...\Ubisoft\Launcher\Installs` | `uplay://launch/<id>/0` |
| Riot Client | `ProgramData\Riot Games\Metadata\*.product_settings.yaml` | `RiotClientServices.exe --launch-product=… --launch-patchline=…` |
| EA app | Uninstall entries + `__Installer\installerdata.xml` | the game exe (EA's own sign-in takes over) |
| Rockstar | Uninstall entries + `HKLM\...\Rockstar Games` | the game exe (Rockstar Launcher takes over) |

**Honest limits:**
- Only Steam stores playtime locally, so only Steam playtime is shown, clearly labelled as Steam's figure. Every other figure is time TURBEX recorded itself, from the moment the game's process starts until it closes. Nothing is estimated.
- Games appear once they are installed. A game you uninstall later stays in the library as "Not installed". TURBEX does not fetch the full list of games you own, because that would require signing in to platform accounts, and TURBEX never handles accounts.
- Epic and Ubisoft ignore launch arguments when a game starts through their client. They apply in "Direct" mode.
- TURBEX does not bypass DRM or sign-in. When a game needs its platform, the platform opens.

## Plugins (new platforms)
Create a folder `%APPDATA%\TURBEX\plugins\<name>\` containing:
```json
// plugin.json
{"id": "itch", "name": "itch.io", "version": "1.0", "author": "you",
 "entry": "plugin.py", "class": "ItchIntegration", "sha256": "<SHA-256 of plugin.py>"}
```
```python
# plugin.py
from integrations.base import Integration
from core.models import DiscoveredGame
class ItchIntegration(Integration):
    id = "itch"; name = "itch.io"
    def is_available(self, env): ...
    def discover(self, env): return [DiscoveredGame("itch", "id", "Title", install_path=..., executable=...)]
    def launch_plan(self, src, settings, env): return self.direct_plan(src, settings)
```
A plugin runs only after you click **Trust & enable** under Settings → Plugins. It is blocked again automatically if its file changes or its checksum doesn't match.

## Data and privacy
Everything is stored in `%APPDATA%\TURBEX\`: the library (`turbex.db`), covers, logs and backups. TURBEX never stores passwords or sign-in tokens. Cover downloads from Steam's image servers, and title-based cover matching, can both be turned off in Settings → Privacy.

## Shortcuts
`Ctrl+K` quick search · `Ctrl+F` search bar · `F5` scan · `Ctrl+N` add game · `Ctrl+1..4` pages · `Esc` back

In the search box: `platform:steam` · `cat:fps` · `installed` · `fav`
