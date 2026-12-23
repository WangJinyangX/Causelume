"""Read and check Causelume's literal application version across build manifests."""
import argparse
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
MAVEN = {"m": "http://maven.apache.org/POM/4.0.0"}


def project_version(root: Path = ROOT) -> str:
    project = ET.parse(root / "backend/pom.xml").getroot()
    artifact = project.findtext("m:artifactId", namespaces=MAVEN)
    version = project.findtext("m:version", namespaces=MAVEN)
    if artifact != "causelume" or not version or not re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9][A-Za-z0-9.-]*)?", version
    ):
        raise ValueError("Expected a direct causelume artifactId and literal project version in backend/pom.xml")
    package = json.loads((root / "frontend/package.json").read_text(encoding="utf-8"))
    lock = json.loads((root / "frontend/package-lock.json").read_text(encoding="utf-8"))
    versions = {
        "frontend/package.json": package.get("version"),
        "frontend/package-lock.json": lock.get("version"),
        "frontend/package-lock.json root package": lock.get("packages", {}).get("", {}).get("version"),
    }
    for name, declared in versions.items():
        if declared != version:
            raise ValueError(f"Version in {name} differs from backend/pom.xml")
    return version


def candidate_jar(root: Path = ROOT) -> Path:
    return root / "backend/target" / f"causelume-{project_version(root)}.jar"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", action="store_true", help="print the expected versioned JAR path")
    args = parser.parse_args()
    print(candidate_jar() if args.jar else project_version())


if __name__ == "__main__":
    main()
