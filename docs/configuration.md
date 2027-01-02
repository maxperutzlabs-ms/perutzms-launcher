# Configuration

The launcher shows the applications that its definition files describe. This page describes the format of these files, so that you can look up every field and rule. To add a tool with an example to copy, start with [Add your own tools](add-tools.md). This page also describes [the list of tools](#the-list-of-tools) that the facility maintains, and how to install tools from [private repositories](#private-repositories).

## Definition files

A definition file is a text file in [TOML](https://toml.io) format, saved with the encoding UTF-8. It describes one or more packages. A package is what the launcher installs, updates and uninstalls as a whole. Each package has one or more applications, which the launcher shows as icons.

```toml
[packages.rawtrace-qc]
distribution = "rawtrace-qc"
source = "pypi"
extras = ["gui"]
version = ">=0.3, <0.4"

[packages.rawtrace-qc.applications.gui]
entry_point = "rawtrace-qc-gui"
name = "RawTrace QC"
description = "Interactive quality control reports from mass spectrometry raw files"
documentation = "https://github.com/maxperutzlabs-ms/rawtrace-qc"
```

The name after `packages.` is the package ID, and the name after `applications.` is the application ID. IDs identify a package and its applications across definition files, so they must not change. An application ID must be unique within its package.

The application ID is a name you choose, not the program to start (that is `entry_point`). Name it after the role of the application in its package, for example `gui`, `cli` or `viewer`, and not after the program. The ID then stays the same when a tool renames its program, and files that change the application keep working.

A file may set only some fields of a package that another file defines, for example only `visible = false` for an application. The launcher checks that every package is complete after it has combined all files.

The launcher rejects a field it does not know, so that a misspelled field is not ignored without notice.

## Package fields

| Field | Required | Value |
| --- | --- | --- |
| `distribution` | yes | Name of the Python package to install, for example `"rawtrace-qc"`. Letters, digits, `.`, `_` and `-`, starting and ending with a letter or digit. |
| `source` | yes | `"pypi"` to install from the Python Package Index (PyPI), or `"git"` to install from a git repository. |
| `url` | for `git` | Address of the git repository. Starts with `https://` or `ssh://`, without a password or access token. An `ssh://` address has a `/` before the path, not a `:`, for example `ssh://git@github.com/my-group/my-tool`. |
| `tag` | no | Only for `git`: release tag of the git repository to install, for example `"v0.4.0"`. Without it, the launcher installs the newest release tag. |
| `extras` | no | List of optional features (extras) of the package to install, for example `["gui"]`. |
| `version` | no | Versions to allow, for example `">=0.3, <0.4"`. For exactly one version, write `"==0.3"`. Without it, every version is allowed. For `git`, it limits the release tags to install, and only without `tag`. For `pypi`, the strip marks an update only if the newest version is allowed and no [release cooldown](#release-cooldowns) holds it back; "Update" still installs the newest allowed version. |

For example, with the application that every package needs:

```toml
[packages.my-tool]
distribution = "my-tool"
source = "git"
url = "https://github.com/my-group/my-tool"
extras = ["gui"]
version = ">=1.2, <2"

[packages.my-tool.applications.gui]
name = "My Tool"
entry_point = "my-tool-gui"
```

A git source either installs exactly the release tag in `tag`, or, without `tag`, follows the newest release tag of the repository that `version` allows. A release tag is a tag that is a version number, with or without a leading `v`, for example `v1.2.0` or `26.1`; other tags, such as `latest` or `my-tool-1.2.0`, are ignored. Pre-releases, such as `v2.0rc1`, count only if `version` names one, for example `">=2.0rc1"`, or if the repository has no other release tag that `version` allows.

To update a tool with a fixed `tag`, change its `tag`. A tool that follows the newest release tag is updated with "Update", which installs the newest release tag if it is newer than the installed one; the strip marks the tool when there is such a tag. A git source cannot have both `tag` and `version`, and a PyPI source cannot have a `url` or a `tag`.

Installing from a git source needs the program [Git](https://git-scm.com/downloads). Do not put a password or access token in the `url`. For a private repository, see [Private repositories](#private-repositories).

## Application fields

Every package needs at least one application.

| Field | Required | Value |
| --- | --- | --- |
| `name` | yes | Name to show in the launcher. |
| `entry_point` | no | Name of the program to start, for example `"rawtrace-qc-gui"`. A bare name: letters, digits, `.`, `_` and `-`, without a folder, spaces, arguments or `.exe`. |
| `description` | no | Description to show in the launcher. |
| `visible` | no | `true` (default) to show the application, `false` to hide it. A hidden application stays installed. |
| `documentation` | no | Web address of the documentation. Starts with `https://` or `http://`. |
| `icon` | no | Web address of the icon, a PNG picture, for example `"https://raw.githubusercontent.com/my-group/my-tool/main/icon.png"`. See [Icons](#icons). |
| `icon_dark` | no | Web address of another icon for the dark mode of Windows. |

For example, with the package that the application belongs to:

```toml
[packages.my-tool]
distribution = "my-tool"
source = "pypi"

[packages.my-tool.applications.gui]
name = "My Tool"
entry_point = "my-tool-gui"
description = "Shows what my tool does"
visible = true
documentation = "https://github.com/my-group/my-tool"
icon = "https://raw.githubusercontent.com/my-group/my-tool/main/icon.png"
icon_dark = "https://raw.githubusercontent.com/my-group/my-tool/main/icon-dark.png"
```

An application without an `entry_point` is install-only: you can install, update and uninstall it from the launcher, but it has nothing to start. Use it for a tool without a graphical interface, such as a command line tool.

### Icons

`icon` and `icon_dark` are links to pictures. If an application has only one of them, it is used for both the light and the dark mode. An application without a link is shown with the initials of its name, and so is one whose picture has not been downloaded yet or cannot be read.

The launcher downloads the pictures again with each check for updates: when it starts, once a day, and when you choose "Refresh". So you can replace a picture without changing its address. If a download fails or the picture does not have the right format, the launcher keeps the picture that it has and writes the reason to its log file.

The best picture is a square PNG of 256 × 256 pixels:

- **Format:** only PNG, square, from 128 to 1024 pixels wide, and at most 1 MB.
- **Corners:** fill the whole square and do not round the corners, because the launcher rounds them.
- **Content:** keep the main shape in the inner 80 % of the picture. Put nothing important only in the lower right corner, where the launcher shows the state of the tool.

The address must start with `https://` and must not contain a user name, a password, `?` or `#`. Anyone must be able to download the picture without signing in, so a picture in a private repository does not work. For a picture on GitHub, use the address of the file itself, not of its page: it starts with `https://raw.githubusercontent.com/`.

`icon` can also be a plain name, such as `"rawtrace-qc"`, as in files for earlier versions of the launcher. A name counts as no link.

Launchers up to version 0.4.0 reject a file that contains `icon_dark` or a link in `icon`. If others use your list of tools, add the links only when all of them have a newer launcher; until then, an older launcher keeps the list that it has.

If your own file replaces the icon of a tool that has both fields, set both of them. Otherwise the other mode keeps its old icon.

## Release cooldowns

A release cooldown is the number of days that a release must be old before the launcher installs it. A list of tools, that is, the default configuration or a file that you use in its place (see [The list of tools](#the-list-of-tools)), can set the cooldown of single packages.

Your own definition files cannot do this: the launcher rejects a file that contains the table `cooldowns`. Set your cooldowns in the settings of the launcher instead, on the page "Release cooldown" (see [Release cooldown](updates.md#release-cooldown)).

In a list of tools, the table is at the top level of the file:

```toml
[cooldowns]
rawtrace-qc = 1
my-library = 0
```

- The name is that of the Python package on PyPI, as in `distribution`, not a package ID. Upper and lower case, `.`, `_` and `-` make no difference, and a package must not be listed twice in different spellings.
- The value is a whole number of days from 0 to 99. 0 means no cooldown.
- The cooldown applies wherever the package is installed, also as a dependency of another tool. So the package does not have to be a tool in the list, for example if it is a library that several tools share.
- A cooldown that you set for a package in the settings of the launcher replaces the one from the list of tools.
- A package without a cooldown of its own gets the general cooldown of the launcher. However, if your uv settings (`uv.toml`) have an entry for this package in `exclude-newer-package`, uv uses that entry.

When a new version of the list of tools changes a cooldown, the launcher asks you to accept the change, as for every change of what is installed.

## Where the files are

The default configuration defines the facility's public tools, for example RawTrace QC (package ID `rawtrace-qc`, application ID `gui`) and XlsxPress (package ID `xlsxpress`, application ID `cli`). See [The list of tools](#the-list-of-tools) for how the launcher updates it.

Your own definition files are in the folder `definitions` inside the launcher's configuration folder. On Windows, this is:

```
%LOCALAPPDATA%\perutzms\perutzms-launcher\definitions
```

To open it, choose "Settings…" in the strip's menu and click "Open folder" on the page "Tools", which also creates the folder if it does not exist. A definition file can have any name that ends in `.toml`, for example:

```
%LOCALAPPDATA%\perutzms\perutzms-launcher\definitions\my-tools.toml
```

The folder may contain several definition files, and the launcher reads every file in it whose name ends in `.toml`. It ignores files with another ending, such as `my-tools.toml.txt` or `notes.md`, and files in subfolders of `definitions`. File Explorer hides the ending of some file names; to see full file names, turn on "View" > "Show" > "File name extensions".

After you have added or changed a file, choose "Refresh" in the strip's menu.

Two of your files must not set the same field of a package to different values (see [Conflicts](#conflicts)). The launcher shows the applications of the packages of the default configuration first, then those of the packages that only your files define: file by file in alphabetical order of the file names, and within a file in the order in which the file defines them. If one of your files cannot be read or is invalid, the launcher shows the problem and ignores that file; your other files still apply.

## The list of tools

The facility keeps its list of tools, the default configuration, in a file on GitHub, so that it can add, change and remove tools without a new version of the launcher. The launcher comes with a copy of the list, which it shows at the first start, and downloads the current list together with its check for updates (see [Updates](updates.md)). Without network, it keeps the list that it has: the one it used last, or else its own copy.

A change of names, descriptions, icons, documentation links, visibility or order applies by itself. When the list adds or removes tools, or changes what is installed or started, "New list" appears at the end of the strip. Click it to see the changes, and choose "Accept changes" to use the new list. Until you accept it, the launcher keeps the list in use, also its names and descriptions. An accepted change does not install, update or remove anything by itself: a new tool is shown as not installed, a tool that is installed differently from its new definition says so in its tooltip; choose "Reinstall" to apply the new definition, and an installed tool that is no longer in the list appears on the page "Tools" of the settings, where you can uninstall it.

![The dialog The facility changed its list of tools. It lists pycowsay as a new tool and XlsxPress as changed, with a release cooldown of 3 days instead of 1 day. The buttons are Accept changes and Not now.](assets/pictures/list-changed-light.png#only-light){ width="616" }
![The dialog The facility changed its list of tools. It lists pycowsay as a new tool and XlsxPress as changed, with a release cooldown of 3 days instead of 1 day. The buttons are Accept changes and Not now.](assets/pictures/list-changed-dark.png#only-dark){ width="616" }

To change a single tool, for example to hide it or to install a certain version, use a definition file of your own (see [Where the files are](#where-the-files-are)). Don't change the downloaded list, which the launcher keeps as `default_configuration.toml` in the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher`: the next download replaces it, and your own files apply on top of whichever list is in use.

You can use a list of your own instead of the facility's, for example one that your group maintains; [A list for your group](add-tools.md#a-list-for-your-group) describes the steps. The launcher then checks the address of that file for changes. Your file replaces the facility's list completely: a tool that is not in it disappears from the strip, unless one of your definition files defines it completely. Remove your settings for tools that are not in the new list: a file that only changes such a tool, for example to hide it, makes the launcher show a message.

- The file has the format of a definition file (see [Definition files](#definition-files)), and it must define each of its tools completely, without help from other files.
- The address must start with `https://`, and anyone must be able to download the file without signing in. The launcher cannot download a file from a private repository.
- For a file on GitHub, use the address of the file itself, which you get with "Raw", not of its page.

If a new version of the launcher downloads the facility's list from a new address, it switches to that address by itself. If you use an address of your own, it asks once whether to switch; cancelling keeps your address. Switching changes only the address: the launcher keeps the list in use until a download from the new address brings changes.

## How files are combined

The launcher combines all definition files into one configuration. Each file has a priority level, and a file of a higher level overrides a file of a lower level:

| Level | Files |
| --- | --- |
| 0 | The default configuration: the accepted download, or else the copy that comes with the launcher |
| 1 | Your own definition files |

The files are combined field by field, keyed by package ID and application ID:

- A field that a higher level sets replaces the value of the lower level. This also holds for a list: `extras = ["gui"]` replaces the whole list, it does not add to it.
- A field that a higher level does not set keeps the value of the lower level.
- Applications are combined by their ID. A file can change some fields of an application, or add an application to a package that another file defines.

For example, this file hides the application `gui` of the package `rawtrace-qc` of the default configuration and changes nothing else:

```toml
[packages.rawtrace-qc.applications.gui]
visible = false
```

A field cannot be removed by a file of a higher level, only replaced. The one exception are `tag` and `version`, which a git source cannot have both: a file of a higher level that sets one of them removes the other one. So your own file can pin a tool that follows the newest release tag to one `tag`, or let a tool with a fixed `tag` follow the newest release tag that its `version` allows. Within one level, a package must not get both.

### Conflicts

The settings of a level do not apply to a package, and the launcher shows the problem, if:

- two files of the level set the same field of the package to different values. Set the field in only one of these files, or set it to the same value in all of them. Version constraints and extras count as equal if they mean the same, for example `">=0.3, <0.4"` and `"<0.4,>=0.3"`.
- the package is incomplete or contradictory after the files of the level are combined with those below, for example because your file sets `tag` for a package from PyPI, or because two of your files set `tag` and `version` of the same package. A file that defines only part of a package is fine as long as all files together complete it.

The message names the files and the settings that are not applied. The launcher then uses the package as the levels below define it, for example as the default configuration defines it, so the tool stays in the strip. If no level below defines a complete package, the package is not used.

The launcher also does not use two packages with different IDs that install the same Python package (`distribution`). To change a package, use its package ID; do not define it again under another ID.

The other packages can still be used.

## Example: a tool from a git repository

This package follows the newest release tag of the repository, but stays below version 2:

```toml
[packages.my-tool]
distribution = "my-tool"
source = "git"
url = "https://github.com/my-group/my-tool"
version = "<2"

[packages.my-tool.applications.gui]
entry_point = "my-tool-gui"
name = "My Tool"
description = "Shows what my tool does"
```

To install exactly one release tag instead, replace `version` with `tag`:

```toml
[packages.my-tool]
distribution = "my-tool"
source = "git"
url = "https://github.com/my-group/my-tool"
tag = "v1.2.0"

[packages.my-tool.applications.gui]
entry_point = "my-tool-gui"
name = "My Tool"
description = "Shows what my tool does"
```

## Private repositories

A tool can come from a git repository instead of PyPI. Installing it needs the program [Git](https://git-scm.com/downloads). For a private repository, Git must already have a sign-in for it on your computer, because the launcher never asks you to sign in. Without one, the installation fails with a message that the repository could not be reached.

Git for Windows comes with Git Credential Manager, which stores the sign-in for an address that starts with `https://`. To store it, open a new PowerShell after installing Git and clone the repository once, with the address from the definition file:

```powershell
git clone https://github.com/my-group/my-tool
```

Sign in in the window that opens. Git Credential Manager then remembers the sign-in, and you can delete the folder `my-tool` that the command created. Install the tool from the launcher afterwards.
