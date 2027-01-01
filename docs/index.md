# PerutzMS Launcher

PerutzMS Launcher puts the Python tools of the [mass spectrometry facility of the Max Perutz Labs](https://github.com/maxperutzlabs-ms) on your Windows desktop. From a small strip of icons at the edge of the screen, you install, start and update them, without using the command line for each tool.

- **Install and start with a click:** click an icon to install its tool, and click it again to start it.
- **Stay up to date:** the launcher marks tools that have a newer version, updates them one by one or all at once, and updates itself.
- **Keep tools apart:** every tool gets its own Python environment through [uv](https://docs.astral.sh/uv/), so tools do not interfere with each other or with other Python installations on your computer.
- **Wait before installing new releases:** new releases can be faulty or malicious, so the launcher installs them only after a [waiting time](updates.md#release-cooldown) that you can change.
- **Repair damaged tools:** the launcher recognises a damaged installation, and a click installs the tool again.
- **Add your own tools:** a short text file adds [any Python tool](add-tools.md) from PyPI or a git repository, also from a private one.

## Available tools

The launcher comes with the facility's public tools:

| Tool | What it does |
| --- | --- |
| [RawTrace QC](https://github.com/maxperutzlabs-ms/rawtrace-qc) | Creates interactive quality control reports from Thermo and Bruker mass spectrometry raw files. |
| [XlsxPress](https://github.com/maxperutzlabs-ms/xlsxpress) | Opens text and Parquet tables in Excel without changing their values. It has no window of its own; its documentation describes how to use it from File Explorer. |

## Where to go next

- **New here?** [Install the launcher](install.md) and your first tool.
- **What does this sign mean?** [Use the launcher](use.md) explains the strip, its badges, its menus and the settings.
- **Missing a tool?** [Add your own tools](add-tools.md), or share a list of tools with your group.
- **Something does not work?** Look for what you see in [Troubleshooting](troubleshooting.md).
