import json
import re
from collections import Counter
from pathlib import Path
import tempfile
import unittest

from project_version import ROOT, candidate_jar, project_version


class ProjectVersionTest(unittest.TestCase):
    def make_project(self, root, version="2.3.4", artifact="causelume"):
        (root / "backend").mkdir()
        (root / "frontend").mkdir()
        literal = f"<version>{version}</version>" if version is not None else ""
        (root / "backend/pom.xml").write_text(
            '<project xmlns="http://maven.apache.org/POM/4.0.0">'
            '<parent><artifactId>parent</artifactId><version>9.9.9</version></parent>'
            f"<artifactId>{artifact}</artifactId>{literal}</project>", encoding="utf-8"
        )
        self.manifests(root, "2.3.4")

    def manifests(self, root, version, lock_version=None, lock_root_version=None):
        (root / "frontend/package.json").write_text(json.dumps({"version": version}), encoding="utf-8")
        (root / "frontend/package-lock.json").write_text(json.dumps({
            "version": lock_version if lock_version is not None else version,
            "packages": {"": {"version": lock_root_version if lock_root_version is not None else version}},
        }), encoding="utf-8")

    def test_checked_out_metadata_matches(self):
        version = project_version(ROOT)
        self.assertEqual(candidate_jar(ROOT), ROOT / "backend/target" / f"causelume-{version}.jar")

    def test_current_compose_default_tags_match_project_version(self):
        version = project_version(ROOT)
        pattern = re.compile(r"\$\{(APP_IMAGE|AGENT_IMAGE|HOLMES_IMAGE):-ghcr\.io/wangjinyangx/causelume-(app|agent|holmes):v([^}]+)\}")
        default = pattern.findall((ROOT / "compose.yaml").read_text(encoding="utf-8"))
        prod = pattern.findall((ROOT / "deploy/compose/production.yaml").read_text(encoding="utf-8"))
        self.assertEqual(Counter(default), Counter({("APP_IMAGE", "app", version): 1,
                         ("AGENT_IMAGE", "agent", version): 2, ("HOLMES_IMAGE", "holmes", version): 1}))
        self.assertEqual(prod, [("HOLMES_IMAGE", "holmes", version)])

    def test_new_version_uses_project_not_parent_or_stale_jar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root)
            target = root / "backend/target"
            target.mkdir()
            (target / "causelume-1.0.0.jar").touch()
            self.assertEqual(project_version(root), "2.3.4")
            self.assertEqual(candidate_jar(root), target / "causelume-2.3.4.jar")

    def test_each_frontend_version_must_match(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root)
            for package, lock, lock_root in [("1.0.0", "2.3.4", "2.3.4"),
                                              ("2.3.4", "1.0.0", "2.3.4"),
                                              ("2.3.4", "2.3.4", "1.0.0")]:
                with self.subTest(package=package, lock=lock, lock_root=lock_root):
                    self.manifests(root, package, lock, lock_root)
                    with self.assertRaises(ValueError):
                        project_version(root)

    def test_missing_direct_version_is_not_inherited_from_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root, version=None)
            with self.assertRaises(ValueError):
                project_version(root)

    def test_dynamic_or_path_versions_and_wrong_artifact_are_rejected(self):
        for version, artifact in [("${revision}", "causelume"), ("../../2.3.4", "causelume"),
                                  ("2.3.4", "other")]:
            with self.subTest(version=version, artifact=artifact), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.make_project(root, version, artifact)
                with self.assertRaises(ValueError):
                    candidate_jar(root)


if __name__ == "__main__":
    unittest.main()
