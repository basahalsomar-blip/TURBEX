"""Single source of truth for the app version and the GitHub repository used for updates.

The build script reads these values (exe version info, installer version), and the release
workflow checks that the git tag (vX.Y.Z) matches __version__.
"""
__version__ = "1.16.0"

# GitHub repository ("owner/name") whose Releases publish Setup.exe.
# It can also be changed at runtime in Settings > Updates (stored as the "update_repo" setting).
GITHUB_REPO = "basahalsomar-blip/TURBEX"

APP_ID = "TURBEX.UniversalGameLauncher"     # Windows AppUserModelID (taskbar, Start menu, notifications)
