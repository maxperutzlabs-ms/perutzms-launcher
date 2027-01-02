# Updates

The launcher looks for newer versions of itself and of the tools when it starts, once a day while it runs, and when you choose "Refresh" in the strip's menu. It installs nothing without asking you. The top of the strip's menu says when it last looked.

## Update the tools

When a newer version of a tool is available, its icon gets a round grey badge with an arrow pointing up:

![Icon in full colours with a grey badge: an arrow pointing up](assets/pictures/icon-update-light.png#only-light){ .off-glb width="60" }
![Icon in full colours with a grey badge: an arrow pointing up](assets/pictures/icon-update-dark.png#only-dark){ .off-glb width="60" }

- **One tool:** right-click its icon and choose "Update to" the new version.
- **All tools:** choose "Update all tools…" in the strip's menu. The launcher updates them one after another. If one of them cannot be updated, the others are still updated, and a message at the end names the ones that failed.

Close a tool before you update it. The launcher does not change a tool that is running.

"Update…" is also in the menu when no newer version is known. It then looks for one and installs it if there is one.

A new version that the [release cooldown](#release-cooldown) still holds back, or that needs a package that is held back, is not shown until it can be installed.

### Tools from a git repository

A tool from a git repository follows the newest release tag of the repository that its definition allows. If its definition has a fixed `tag`, the tool has no "Update…"; change the `tag` instead (see [Configuration](configuration.md#package-fields)).

For such a tool, the launcher does not check whether the packages that it needs are held back by the release cooldown. So a new version can be shown although installing it fails for now.

## Update the launcher

When a newer version of the launcher is ready, a card appears beside the strip, and the ☰ button gets a dot:

![The strip with a dot on the ☰ button, and beside it a card that says: Launcher 0.5.0 is ready, you have 0.4.0. The buttons of the card are See what is new and Later.](assets/pictures/update-card-light.png#only-light){ width="350" }
![The strip with a dot on the ☰ button, and beside it a card that says: Launcher 0.5.0 is ready, you have 0.4.0. The buttons of the card are See what is new and Later.](assets/pictures/update-card-dark.png#only-dark){ width="350" }

If the strip hides automatically, the card hides and appears together with it.

1. Click "See what is new" on the card, or choose "Update launcher…" in the strip's menu. A window shows what has changed since your version.
2. Click "Update now". The launcher closes, updates itself and starts again, and then says whether the update worked.

This can take a few minutes, during which you see nothing of the launcher. Don't start it yourself in that time. Your open tools keep running.

If you choose "Later" on the card, or "Not now" in the window, the card does not come back for this version. The dot and the menu entry stay until you update, and the next version shows the card again.

![The ☰ button with a dot](assets/pictures/notice-launcher-light.png#only-light){ .off-glb width="60" }
![The ☰ button with a dot](assets/pictures/notice-launcher-dark.png#only-dark){ .off-glb width="60" }

If the launcher cannot load the list of changes, it links to the [releases page](https://github.com/maxperutzlabs-ms/perutzms-launcher/releases) instead, and you can still update. If the update fails or is not offered, see [The launcher cannot update itself](troubleshooting.md#the-launcher-cannot-update-itself).

## Release cooldown

A new release of a package can be faulty or even malicious. Such a release is often noticed and removed within a few days. Therefore the launcher installs a release from PyPI, the public collection of Python packages, only when it is at least 7 days old. This applies to every installation, reinstallation and update, to the packages that a tool needs, and to the check for updates. A tool from a git repository has no cooldown itself, but the packages that it needs do.

The launcher itself has a cooldown of 1 day. The list of tools can set the cooldown of single packages; the facility's list sets 1 day for RawTrace QC and XlsxPress.

### Change the cooldown

Choose "Settings…" in the strip's menu and open the page "Release cooldown":

![The settings page Release cooldown. Releases have to be at least 7 days old. The exceptions are perutzms-launcher, rawtrace-qc and xlsxpress with 1 day, and pycowsay with 1 day, which is marked as added by you and has a button to remove it.](assets/pictures/settings-cooldown-light.png#only-light){ width="756" }
![The settings page Release cooldown. Releases have to be at least 7 days old. The exceptions are perutzms-launcher, rawtrace-qc and xlsxpress with 1 day, and pycowsay with 1 day, which is marked as added by you and has a button to remove it.](assets/pictures/settings-cooldown-dark.png#only-dark){ width="756" }

- "Install releases that are at least … days old" is the general cooldown. It applies to every package without a cooldown of its own. 0 days switches the protection off, and the page warns you. The longest cooldown is 99 days.
- "Exceptions" lists the packages with a cooldown of their own, and says which of them you have changed or added. You can change the days, or add a package by its name on PyPI, for example to get the releases of a library sooner. The cooldown applies wherever the package is installed, also when another tool needs it. "Reset to" brings the default back, and "Remove" removes a package that you added.

Your changes count when you open another page or close the window. The launcher then checks for updates again. A name that you typed but did not add counts as added, unless it is not a valid package name: then it stays in the field, marked as wrong, and is not used.

uv remembers the cooldowns with which a tool was installed. After you remove a package from the exceptions or choose uv's own settings, the check for updates can therefore still use the earlier cooldown for an installed tool. "Update…" in the menu of the tool uses the new settings at once, and so does the check from then on.

### If you have your own uv settings

This matters only if a cooldown is set in uv's own settings: in your user settings, the file `%APPDATA%\uv\uv.toml`, or in the settings for all users of the computer, `%PROGRAMDATA%\uv\uv.toml`. For tools, uv ignores a `uv.toml` in any other folder, for example in a project.

- What you set in the launcher goes before your uv settings. To leave the general cooldown to `uv.toml`, tick "Use the settings of uv instead".
- An entry for a package under `exclude-newer-package` in `uv.toml` still applies if the package is not in the launcher's list of exceptions.
