"""Prepare a release: pick the version, update manifest.json and CHANGELOG.md.

Run by .github/workflows/release.yml after Validate passes on a push to main.
Prints the version and writes the release notes to the path in argv[1].

- If manifest.json's version has no tag yet, that version is used, so a
  minor or major bump is made by setting it by hand.
- Otherwise the patch number goes up by one.
- The "## Unreleased" section of CHANGELOG.md becomes the version's section.
  If it's missing or empty, the commit titles since the last tag are used.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

MANIFEST = Path("custom_components/gardena_sileno_local/manifest.json")
CHANGELOG = Path("CHANGELOG.md")
# Shown after the version in the changelog and the release title.
LABEL = "(beta)"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def next_version(current: str, tags: set[str]) -> str:
    if f"v{current}" not in tags:
        return current
    major, minor, patch = (int(part) for part in current.split("."))
    return f"{major}.{minor}.{patch + 1}"


def commit_titles(since: str | None) -> str:
    """Commit titles since a tag, without earlier release commits."""
    log = git("log", "--format=%s", f"{since}..HEAD" if since else "HEAD")
    titles = [t for t in log.splitlines() if t and not t.startswith("release: ")]
    return "\n".join(f"- {title}" for title in titles) or "- Maintenance."


def update_changelog(text: str, version: str, fallback: str) -> tuple[str, str]:
    """Return the new changelog and the version's notes."""
    heading = f"## {version} {LABEL}"
    unreleased = re.search(r"^## Unreleased\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    if heading not in text:
        body = unreleased.group(1).strip() if unreleased else ""
        section = f"{heading}\n\n{body or fallback}\n\n"
        if unreleased:
            text = text[: unreleased.start()] + section + text[unreleased.end() :]
        else:
            first = re.search(r"^## ", text, re.MULTILINE)
            at = first.start() if first else len(text)
            text = text[:at] + section + text[at:]
    notes = re.search(rf"^{re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    return text, notes.group(1).strip()


def main(notes_path: str) -> None:
    tags = set(git("tag", "--list", "v*").split())
    manifest_text = MANIFEST.read_text(encoding="utf-8")
    current = json.loads(manifest_text)["version"]
    version = next_version(current, tags)
    if version != current:
        # Replace only the value, so the file's layout stays as it is.
        manifest_text = manifest_text.replace(f'"version": "{current}"', f'"version": "{version}"')
        MANIFEST.write_text(manifest_text, encoding="utf-8")

    try:
        last_tag = git("describe", "--tags", "--abbrev=0", "--match", "v*").strip()
    except subprocess.CalledProcessError:
        last_tag = None
    changelog, notes = update_changelog(
        CHANGELOG.read_text(encoding="utf-8"), version, commit_titles(last_tag)
    )
    CHANGELOG.write_text(changelog, encoding="utf-8")
    Path(notes_path).write_text(notes + "\n", encoding="utf-8")
    print(version)


if __name__ == "__main__":
    main(sys.argv[1])
