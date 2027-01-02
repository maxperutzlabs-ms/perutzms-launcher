# PerutzMS Launcher

![The strip: the icons of RawTrace QC and XlsxPress, a dividing line and the ☰ button.](assets/pictures/strip-plain-light.png#only-light){ .off-glb align="right" width="96" }
![The strip: the icons of RawTrace QC and XlsxPress, a dividing line and the ☰ button.](assets/pictures/strip-plain-dark.png#only-dark){ .off-glb align="right" width="96" }

PerutzMS Launcher is a small strip of icons at the edge of your Windows screen. Each icon is a tool, a program that you install with one click, start with the next, and keep up to date without using the command line. The launcher comes with the tools of the [mass spectrometry facility of the Max Perutz Labs](https://github.com/maxperutzlabs-ms), and you can [add other Python tools](add-tools.md).

- **Update when it suits you:** the launcher shows when there is a newer version of a tool or of itself, and installs it only when you say so.
- **Keep tools apart:** every tool gets its own Python environment through [uv](https://docs.astral.sh/uv/), so tools do not interfere with each other or with other Python installations on your computer.
- **Wait before installing new releases:** new releases can be faulty or malicious, so the launcher installs them only after a [waiting time](updates.md#release-cooldown) that you can change.
- **Repair damaged tools:** the launcher recognises a damaged installation, and a click installs the tool again.

## Install and start a tool

<video controls muted playsinline preload="none" width="1920" height="1200" poster="assets/videos/install-tool-v1.png" aria-label="Silent video: RawTrace QC is installed and started with the launcher.">
  <source src="assets/videos/install-tool-v1.mp4" type="video/mp4">
</video>

The video (half a minute, no sound) shows how you install RawTrace QC with a click on its icon and a click on "Install", and start it with another click. It is drawn from the real windows of both programs, and the wait for the installation, which can take a few minutes, is shortened.

## Available tools

The launcher comes with the facility's public tools:

| Tool | What it does |
| --- | --- |
| [RawTrace&nbsp;QC](https://github.com/maxperutzlabs-ms/rawtrace-qc) | Creates interactive quality control reports from Thermo and Bruker mass spectrometry raw files. |
| [XlsxPress](https://github.com/maxperutzlabs-ms/xlsxpress) | Opens text and Parquet tables in Excel without changing their values. You use it from File Explorer, after you have [set it up once](install.md#set-up-xlsxpress). |

## Find what you need

- **New here?** [Install the launcher](install.md) and your first tool.
- **What does this sign mean?** [Use the launcher](use.md) explains the strip, its badges, its menus and the settings.
- **Missing a tool?** [Add your own tools](add-tools.md), or share a list of tools with your group.
- **Something does not work?** Look for what you see in [Troubleshooting](troubleshooting.md).
