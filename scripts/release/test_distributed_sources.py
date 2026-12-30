"""Exercise docker-save layer inventories, including files hidden by later layers."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from collect_image_sources import apk_inventory, distributed_layers
import source_release


def layer(files, mode):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode=mode) as archive:
        for name, content in files.items():
            member = tarfile.TarInfo(name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    return data.getvalue()


class SourceTest(unittest.TestCase):
    def test_promotion_requires_the_same_prerelease_and_source_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            names = ["source-manifest.json", "causelume-v1-third-party-sources.zip",
                     "causelume-v1-source.zip", "images.json", "SHA256SUMS"]
            assets = []
            for name in names:
                (root / name).write_bytes(name.encode())
                assets.append({"name": name, "state": "uploaded",
                               "digest": "sha256:" + hashlib.sha256(name.encode()).hexdigest()})
            public = {"id": 42, "tag_name": "v1", "draft": False, "prerelease": True, "immutable": False,
                      "assets": assets[:2]}
            self.assertEqual(source_release.verify(public, "v1", root), "42")
            for change in ({"id": 43}, {"draft": True}, {"prerelease": False}, {"immutable": True},
                           {"tag_name": "v2"}, {"assets": assets[1:]}, {"assets": assets + assets}):
                with self.assertRaises(ValueError):
                    source_release.verify({**public, **change}, "v1", root, "42")
            with self.assertRaises(ValueError):
                source_release.verify(public, "v1", root, "42", complete=True)
            completed = {**public, "assets": assets}
            self.assertEqual(source_release.verify(completed, "v1", root, "42", complete=True), "42")
            (root / "images.json").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                source_release.verify(completed, "v1", root, "42", complete=True)
            (root / "source-manifest.json").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                source_release.verify(public, "v1", root, "42")

    def test_old_and_updated_packages_are_distributed_together(self):
        old = b"P:busybox\nV:1-r1\nL:GPL\no:busybox\nc:old\n"
        current = old.replace(b"r1", b"r2").replace(b"old", b"new")
        database = "lib/apk/db/installed"
        pip = "usr/local/lib/python3.13/site-packages/pip-26.2.2.dist-info/METADATA"
        manifest = [{"RepoTags": ["example:latest"], "Layers": ["base", "upgrade"]}]
        base = layer({database: old, pip: b"metadata"}, "w:gz")
        upgrade = layer({"./" + database: current}, "w")
        content = layer({"manifest.json": json.dumps(manifest).encode(), "base": base, "upgrade": upgrade}, "w")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "image.tar"
            path.write_bytes(content)
            first, second = ["sha256:" + hashlib.sha256(raw).hexdigest() for raw in (gzip.decompress(base), upgrade)]
            identity = {"diffIds": [first, second]}
            rows, versions = distributed_layers(path, "example:latest", identity, apk_inventory(current.decode()))
            self.assertEqual([(row["diffId"], row["packages"][0]["c"]) for row in rows],
                             [(first, "old"), (second, "new")])
            self.assertEqual(versions, ["26.2.2"])
            with self.assertRaisesRegex(ValueError, "Distributed APK"):
                distributed_layers(path, "example:latest", identity, apk_inventory(old.decode()))
            with self.assertRaisesRegex(ValueError, "DiffID"):
                distributed_layers(path, "example:latest", {"diffIds": [second, first]}, apk_inventory(current.decode()))

    def test_missing_package_provenance(self):
        self.assertIsNone(apk_inventory("P:.python-rundeps\nV:1")[0]["o"])
        for item in ("P:busybox\nV:1", "P:.python-rundeps\nV:1\nR:binary"):
            with self.assertRaisesRegex(ValueError, "Missing APK"):
                apk_inventory(item)


if __name__ == "__main__":
    unittest.main()
