"""Bind promotion and attachment checks to the same source prerelease."""
import hashlib
import json
from pathlib import Path
import sys


def verify(release, tag, directory, expected_id=None, complete=False):
    release_id = str(release["id"])
    if (not release_id.isdecimal() or (expected_id is not None and release_id != expected_id)
            or release["draft"] is not False or release["prerelease"] is not True
            or release["immutable"] is not False or release["tag_name"] != tag):
        raise ValueError("Unexpected source prerelease")
    assets = {row["name"]: row for row in release["assets"]}
    required = {"source-manifest.json", f"causelume-{tag}-third-party-sources.zip"}
    remaining = {"images.json", "SHA256SUMS", f"causelume-{tag}-source.zip"}
    if len(assets) != len(release["assets"]) or not required <= assets.keys() <= required | remaining:
        raise ValueError("Unexpected source attachments")
    if complete:
        required |= remaining
    for name in required:
        with (directory / name).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if name not in assets or assets[name]["state"] != "uploaded" or assets[name]["digest"] != "sha256:" + digest:
            raise ValueError("Release attachment differs from candidate: " + name)
    return release_id


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--release-id")
    parser.add_argument("--complete", action="store_true")
    args = parser.parse_args()
    folder = Path("release-assets" if args.complete else "candidate")
    print(verify(json.load(sys.stdin), args.tag, folder, args.release_id, args.complete))
