# Updates

This page describes how the launcher updates itself and the tools, and how old a release must be before the launcher installs it.

## Update the launcher

When a newer version of the launcher is available, a card appears beside the strip, and the ☰ button gets a dot. Click "See what is new" on the card, or choose "Update launcher…" in the strip's menu, to see what is new since your version, and confirm with "Update now": the launcher closes, updates itself and starts again, and then says whether the update worked. This can take a few minutes, during which you see nothing of the launcher; don't start it yourself in that time. The launcher loads the list of changes from GitHub; if it cannot, it links to the [releases page](https://github.com/maxperutzlabs-ms/perutzms-launcher/releases) instead, and you can still update. The launcher looks for a newer version when it starts, once a day while it runs, and when you choose "Refresh" in the strip's menu.

With "Later" on the card, or "Not now" in the question, the card goes and does not come back for this version, also after a restart. The dot and the menu entry stay until you update. The next version shows the card again. If the strip hides automatically, the card hides and appears together with it.

To update the launcher by hand, see [The launcher cannot update itself](https://github.com/maxperutzlabs-ms/perutzms-launcher#the-launcher-cannot-update-itself) in the README.

## Update the tools

The launcher looks for newer versions of the tools together with its own (see [Update the launcher](#update-the-launcher)). When a newer version of a tool is available, its icon gets a round grey badge with an upward arrow in the lower right corner, and its tooltip and details name the new version. To install it, right-click the icon and choose "Update to" that version. A new version that the launcher's release cooldown still holds back, or that needs a package that is held back, is not shown until it can be installed. For a tool from a git repository, the launcher does not check this: the new version is shown, but installing it can fail while a package that it needs is held back. "Update" is also offered when no newer version is known; it then installs one if there is one. "Update all tools…" in the strip's menu updates every tool with a newer version, one after another, after one confirmation. If one of them cannot be updated, the others are still updated, and one message at the end names the ones that failed.

If the launcher cannot check which tools are installed, "Problem" with a red sign appears at the end of the strip; click it to see the reason. The icons get a badge with a question mark, those of tools that cannot be started turn pale, and you cannot install, update or uninstall tools until the check works again ("Refresh" in the strip's menu checks again). Tools can still be started with a click if an earlier check has worked since the launcher was started, or if uv answered but the launcher cannot read its list; their tooltip says so. If the first check after the start fails for another reason, no tool can be started until a check works.

The top of the strip's menu shows the launcher's version and says when it last looked for updates, or that it could not, for example without network. The arrows it found before stay while it runs, and it looks again the next day, or when you choose "Refresh". If it says every time that it could not look, the log names the tool, or the list of tools, and the reason, for example a private repository without a sign-in.

A tool from a git repository follows the newest release tag of the repository that its definition allows, if its definition has no `tag`. A tool with a fixed `tag` in its definition has no "Update"; change its `tag` instead (see [Configuration](configuration.md)).

## Release cooldown

A new release of a package can be faulty or even malicious. Such a release is often noticed and removed within a few days. Therefore the launcher installs a release from PyPI only when it is at least 7 days old. This applies to every installation, reinstallation and update, to the packages that a tool needs, and to the check for updates. The launcher itself has a cooldown of 1 day. The list of tools can set the cooldown of single packages; the facility's list sets 1 day for RawTrace QC and XlsxPress.

To change this, choose "Settings…" in the strip's menu and open the page "Release cooldown":

- "Install releases that are at least … days old" is the general cooldown. It applies to every package without a cooldown of its own. Every cooldown can be at most 99 days. 0 days switches the protection off, and the page warns you. With "Use the settings of uv instead", the launcher leaves the general cooldown to your uv settings (`uv.toml`).
- "Exceptions" lists the packages with a cooldown of their own, and says which of them you have changed or added. You can change the days, or add a package by its name on PyPI, for example to get the releases of a library sooner. The cooldown applies wherever the package is installed, also when another tool needs it. "Reset to" brings the default back, and "Remove" removes a package that you added.

Your changes count when you open another page or close the window. The launcher then checks for updates again. A name that you typed but did not add counts as added, unless it is not a valid package name: then it stays in the field, marked as wrong, and is not used.

What you set in the launcher goes before your uv settings. However, an entry for a package under `exclude-newer-package` in your `uv.toml` still applies to a package that is not in the launcher's list of exceptions. A tool from a git repository has no cooldown itself, but the packages that it needs do.

uv remembers the cooldowns with which a tool was installed. After you remove a package from the exceptions or choose uv's own settings, the check for updates can therefore still use the earlier cooldown for an installed tool. "Update" in the menu of the tool uses the new settings at once, and so does the check from then on.
