# Add your own tools

You can add any Python tool to the strip that can be installed from [PyPI](https://pypi.org), the public collection of Python packages, or from a git repository. To do so, you write a definition file: a short text file that says what to install and how to show it.

This page has examples to copy. [Configuration](configuration.md) explains every field.

## Add a tool step by step

As an example, these steps add `pycowsay`, a tiny tool that is quick to install and to remove again.

1. Click the ☰ button in the strip, choose "Settings…", open the page "Tools" and click "Open folder". The folder for your definition files opens.
2. Open Notepad and paste this text:

    ```toml
    [packages.pycowsay]
    distribution = "pycowsay"
    source = "pypi"

    [packages.pycowsay.applications.cli]
    name = "pycowsay"
    description = "A cow that says what you tell it"
    ```

3. Save the file in the folder as `my-tools.toml`. Choose "All files" as the file type when you save. Otherwise Notepad adds `.txt` to the name, and the launcher ignores the file.
4. Choose "Refresh" in the strip's menu. An icon with the initials of the tool appears in the strip. Click it to install the tool.

    ![The strip with the icons of RawTrace QC and XlsxPress, and below them a grey icon with the initials PY and a badge with a download arrow.](assets/pictures/strip-example-light.png#only-light){ width="390" }
    ![The strip with the icons of RawTrace QC and XlsxPress, and below them a grey icon with the initials PY and a badge with a download arrow.](assets/pictures/strip-example-dark.png#only-dark){ width="390" }

If "Problem" with an amber sign appears instead, click it to see what is wrong in the file.

To remove the tool again, first uninstall it: right-click its icon and choose "Uninstall…". Then delete the file, or the lines of the tool, and choose "Refresh".

You can put several tools in one file, one below the other, or use a file for each of them.

## A tool from PyPI

The example above has the two parts that every tool needs:

- `[packages.pycowsay]` says what to install. `distribution` is the name of the package on PyPI.
- `[packages.pycowsay.applications.cli]` says what to show in the strip. You choose the last part of this line, here `cli`, yourself.

pycowsay is a command line tool without a window. The launcher installs, updates and uninstalls it, but cannot start it: you run it in PowerShell.

A release from PyPI must be at least 7 days old before the launcher installs it. To get the releases of a tool sooner, for example because you publish them yourself, add the tool under "Exceptions" on the page "Release cooldown" of the settings. See [Release cooldown](updates.md#release-cooldown).

## A tool with a window

To start a tool with a click, the launcher must know the name of its program. Add it as `entry_point`. This example adds Thonny, a Python editor for beginners:

```toml
[packages.thonny]
distribution = "thonny"
source = "pypi"

[packages.thonny.applications.gui]
entry_point = "thonny"
name = "Thonny"
description = "A Python editor for beginners"
documentation = "https://thonny.org"
```

The name of the program is the command that the documentation of the tool tells you to type, without anything after it. It can differ from the name of the package. If you cannot find it, install the tool without `entry_point` first and run `uv tool list` in PowerShell, which lists the programs below each tool.

Some tools need an optional part for their window. Their documentation then tells you to install something like `my-tool[gui]`. Write the part in the brackets as `extras = ["gui"]` below `source`.

## A tool from a git repository

A tool that is not on PyPI, for example one from your own group, can come from a git repository. This needs the program [Git](https://git-scm.com/downloads) on your computer. Replace the names and the address with those of your tool:

```toml
[packages.my-tool]
distribution = "my-tool"
source = "git"
url = "https://github.com/my-group/my-tool"

[packages.my-tool.applications.gui]
entry_point = "my-tool-gui"
name = "My Tool"
description = "Shows what my tool does"
```

The launcher installs the newest release tag of the repository, and shows an update when there is a newer one. A release tag is a version number such as `v1.2.0`, so the repository needs at least one of them. To stay at a certain version, add a `tag`; see [Package fields](configuration.md#package-fields).

If the repository is private, sign in once before you install the tool; see [Private repositories](configuration.md#private-repositories).

## Change a tool of the facility

A definition file can also change a tool that is already in the strip. Write only what should be different. Everything else stays as the list of tools says.

This example hides XlsxPress, and keeps RawTrace QC at one version, for example until a project is finished:

```toml
[packages.xlsxpress.applications.cli]
visible = false

[packages.rawtrace-qc]
version = "==0.3.0"
```

The names after `packages.` and `applications.` must be those of the list of tools; see [Where the files are](configuration.md#where-the-files-are).

Choose "Refresh" afterwards. A hidden tool stays installed. If a tool is already installed and your file asks for something else, its icon gets an amber badge with "≠": right-click it and choose "Reinstall…" to apply the change.

To undo a change, delete its lines and choose "Refresh". If the amber badge appears, choose "Reinstall…" again.

## A list for your group

If several people need the same tools, maintain one list for all of them, so that nobody else has to edit files. You put the file with the list online, and then everyone enters its address once in the settings of the launcher. From then on, the launcher looks for changes of the list by itself.

1. Write a file with all tools that the group should see. It replaces the facility's list, so include the facility's tools that you want to keep. You can copy them from the [facility's list](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/src/perutzms_launcher/default_configuration.toml).

    ```toml
    [cooldowns]
    rawtrace-qc = 1

    [packages.rawtrace-qc]
    distribution = "rawtrace-qc"
    source = "pypi"
    extras = ["gui"]

    [packages.rawtrace-qc.applications.gui]
    entry_point = "rawtrace-qc-gui"
    name = "RawTrace QC"
    description = "Interactive quality control reports from mass spectrometry raw files"
    documentation = "https://github.com/maxperutzlabs-ms/rawtrace-qc"

    [packages.my-tool]
    distribution = "my-tool"
    source = "git"
    url = "https://github.com/my-group/my-tool"

    [packages.my-tool.applications.gui]
    entry_point = "my-tool-gui"
    name = "My Tool"
    description = "Shows what my tool does"
    ```

    The part `[cooldowns]` is optional. It sets how many days old a release of a package must be; see [Release cooldowns](configuration.md#release-cooldowns). It is allowed only in such a list, not in your own definition files. For yourself, set cooldowns [in the settings of the launcher](updates.md#change-the-cooldown) instead.

2. Put the file where everyone can download it without signing in, for example in a public GitHub repository.
3. Copy the address of the file itself, not of its page. On GitHub, open the page of the file, click "Raw", and copy the address from the address bar.
4. Everyone in the group chooses "Settings…" in the strip's menu, opens the page "Tool list", chooses "Another list", enters the address and clicks "Check list…". The launcher shows how the list differs from the current one, and uses it after "Accept".

When you change what the list installs or starts, or a cooldown, "New list" appears in everyone's strip, and each of them decides when to accept the change. Changes of names, descriptions and icons apply by themselves.

To go back, choose "Facility list" on the same page, and accept.

Definition files of your own still apply on top of the list. If one of them only changes a tool that is not in the new list, for example to hide it, the launcher shows a problem; delete these lines.
