# Configuration

The launcher shows the applications that its definition files describe. This page describes the format of these files, so that you can add your own tools or change how the facility's tools are shown.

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
description = "Interactive reports from mass spectrometry raw files"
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
| `url` | for `git` | Address of the git repository. Starts with `https://` or `ssh://`, without a password or access token. |
| `tag` | for `git` | Release tag of the git repository to install, for example `"v0.4.0"`. |
| `extras` | no | List of optional features (extras) of the package to install, for example `["gui"]`. |
| `version` | no | Versions to allow, for example `">=0.3, <0.4"`. For exactly one version, write `"==0.3"`. Only for `pypi`. Without it, every version is allowed. |

A git source installs exactly the release tag in `tag`. To update such a tool, change its `tag`. A git source cannot have a `version`, and a PyPI source cannot have a `url` or a `tag`.

Installing from a git source needs the program [Git](https://git-scm.com). Do not put a password or access token in the `url`: Git asks you to sign in when it needs to, for example through Git Credential Manager.

## Application fields

Every package needs at least one application.

| Field | Required | Value |
| --- | --- | --- |
| `name` | yes | Name to show in the launcher. |
| `entry_point` | no | Name of the program to start, for example `"rawtrace-qc-gui"`. A bare name: letters, digits, `.`, `_` and `-`, without a folder, spaces, arguments or `.exe`. |
| `description` | no | Description to show in the launcher. |
| `visible` | no | `true` (default) to show the application, `false` to hide it. A hidden application stays installed. |
| `documentation` | no | Web address of the documentation. Starts with `https://` or `http://`. |

An application without an `entry_point` is install-only: you can install, update and uninstall it from the launcher, but it has nothing to start. Use it for a tool without a graphical interface, such as a command line tool.

## Example: a tool from a git repository

```toml
[packages.xlsxpress]
distribution = "xlsxpress"
source = "git"
url = "https://github.com/maxperutzlabs-ms/xlsxpress"
tag = "v0.4.0"

[packages.xlsxpress.applications.cli]
name = "XlsxPress"
description = "Opens text tables in Excel without changing their values"
```
