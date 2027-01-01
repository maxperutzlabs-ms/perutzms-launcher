"""Copy the videos that the documentation shows from the branch `media`.

Run it from the root of the repository before building or previewing the site:

    uv run --only-group docs scripts/get_docs_videos.py

A page names a video by its path relative to the page, such as
`assets/videos/first-start-v1.mp4` in a page directly in `docs/`. The file comes
from `docs/videos/` on the branch `media` of `origin` and is ignored by git on all
other branches. A file that is already there is kept, because a published video never
changes.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

DOCS_DIRECTORY = Path("docs")
VIDEO_DIRECTORY = DOCS_DIRECTORY / "assets" / "videos"
MEDIA_DIRECTORY = "docs/videos"

_VIDEO = re.compile(r"(?:\.\./)*assets/videos/[\w.-]*\w")


def main() -> int:
    """Copy the missing videos and return the exit code, 1 if a page names a bad one."""
    names = set()
    for page in DOCS_DIRECTORY.rglob("*.md"):
        for link in _VIDEO.findall(page.read_text(encoding="utf-8")):
            video = (page.parent / link).resolve()
            if video.parent != VIDEO_DIRECTORY.resolve():
                print(
                    f"{page.as_posix()}: {link} does not lead to "
                    f"{VIDEO_DIRECTORY.as_posix()}/. Write it relative to the page.",
                    file=sys.stderr,
                )
                return 1
            names.add(video.name)
    missing = sorted(name for name in names if not (VIDEO_DIRECTORY / name).exists())
    if not missing:
        print(f"{len(names)} videos named in the pages, none to copy.")
        return 0

    subprocess.run(["git", "fetch", "origin", "media"], check=True)
    VIDEO_DIRECTORY.mkdir(parents=True, exist_ok=True)
    not_found = []
    for name in missing:
        source = f"FETCH_HEAD:{MEDIA_DIRECTORY}/{name}"
        result = subprocess.run(
            ["git", "show", source], capture_output=True, check=False
        )
        if result.returncode == 0:
            (VIDEO_DIRECTORY / name).write_bytes(result.stdout)
            print(f"Copied {name}.")
        else:
            not_found.append(name)
    if not_found:
        print(
            f"Not found in {MEDIA_DIRECTORY}/ on the branch media: "
            f"{', '.join(not_found)}. Add the files there or correct the pages.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
