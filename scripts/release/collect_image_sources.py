"""Collect the exact runtime sources and upstream build recipes for the release images.

Run after building the final images. Downloads use official distribution indexes and
their checksums; any missing source stops packaging instead of producing a partial bundle.
"""
import argparse
import gzip
import hashlib
from http.client import HTTPException
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import zipfile

from candidate_metadata import release_labels
from image_identity import archive_identity
from java_source_materials import CENTRAL, collect_java
from java_reviewed_legal import ReviewedJavaLegal

HOLMES_REVISION = "9b3654e2c05f10637bf9bb7cee6883762ed59b8d"
HOLMES_VERSION = "0.49.0"


def docker(image, *command):
    return subprocess.check_output(["docker", "run", "--rm", "--network", "none", "--entrypoint", command[0], image, *command[1:]])


def paragraphs(text):
    for block in text.strip().split("\n\n"):
        fields, key = {}, None
        for line in block.splitlines():
            if line.startswith(" "):
                fields[key] += "\n" + line.strip()
            elif ":" in line:
                key, value = line.split(":", 1)
                fields[key] = value.strip()
        yield fields


def apk_inventory(text):
    result = []
    for row in paragraphs(text):
        # The official Python build creates this virtual dependency group without a package payload.
        virtual = row["P"] == ".python-rundeps" and "R" not in row
        if not virtual and (not row.get("o") or not row.get("c")):
            raise ValueError("Missing APK source identity for " + row["P"])
        result.append({key: row.get(key) for key in ("P", "V", "L", "o", "c")})
    return result


def distributed_layers(archive, image, identity, runtime):
    # An APK upgrade or pip uninstall leaves the original files in earlier distributed layers.
    inventories = []
    pip_versions = set()
    with tarfile.open(archive) as saved:
        entry, = [row for row in json.load(saved.extractfile("manifest.json")) if image in (row.get("RepoTags") or [])]
        for index, (path, diff_id) in enumerate(zip(entry["Layers"], identity["diffIds"], strict=True)):
            with saved.extractfile(path) as stream:
                compressed = stream.read(2) == b"\x1f\x8b"
                stream.seek(0)
                with gzip.GzipFile(fileobj=stream) if compressed else stream as uncompressed:
                    if "sha256:" + hashlib.file_digest(uncompressed, "sha256").hexdigest() != diff_id:
                        raise ValueError("Layer content differs from its DiffID")
            with saved.extractfile(path) as stream, tarfile.open(fileobj=stream, mode="r|*") as layer:
                for member in layer:
                    name = member.name.removeprefix("./")
                    if name == "lib/apk/db/installed" and member.isfile():
                        packages = apk_inventory(layer.extractfile(member).read().decode())
                        inventories.append({"index": index, "diffId": diff_id, "packages": packages})
                    match = re.fullmatch(r"usr/local/lib/python3\.\d+/site-packages/pip-([\w.]+)\.dist-info/METADATA", name)
                    if match and member.isfile():
                        pip_versions.add(match[1])
    if not inventories or inventories[-1]["packages"] != runtime:
        raise ValueError("Distributed APK inventory differs from the installed one for " + image)
    return inventories, sorted(pip_versions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--holmes", required=True)
    parser.add_argument("--app-archive", type=Path, required=True)
    parser.add_argument("--agent-archive", type=Path, required=True)
    parser.add_argument("--holmes-archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--version", required=True)
    package_sources(parser.parse_args())


def package_sources(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="collect-", dir=output) as folder:
        root = Path(folder)
        bundle, images = collect(args, root)
        with bundle.open("rb") as source:
            checksum = hashlib.file_digest(source, "sha256").hexdigest()
        published = output.parent / bundle.name
        bundle.replace(published)
        (root / "manifest.json").replace(output / "manifest.json")
        print(json.dumps({"bundle": str(published), "bytes": published.stat().st_size,
                          "sha256": checksum, "images": images}), flush=True)


def collect(args, root):
    downloads = []

    def fetch(url, relative, expected=None, algorithm="sha256", record=True, refresh=False):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if refresh or not path.exists() or (expected and hashlib.new(algorithm, path.read_bytes()).hexdigest() != expected):
            # Large source archives have suffered truncated HTTPS transfers in
            # release checks. Retry network failures only, at most three times;
            # HTTP failures and checksum mismatches remain immediate failures.
            for attempt in range(1, 4):
                print(f"Downloading ({attempt}/3) " + url, flush=True)
                try:
                    with urlopen(Request(url, headers={"User-Agent": "Causelume-source-bundle"}), timeout=120) as response:
                        if url.startswith(CENTRAL) and response.geturl() != url:
                            raise RuntimeError("Unexpected redirect for official Maven release material")
                        data = response.read()
                    break
                except HTTPError:
                    raise
                except (URLError, OSError, HTTPException) as failure:
                    if attempt == 3:
                        raise RuntimeError("Source download failed after three network attempts: " + url) from failure
            if expected and hashlib.new(algorithm, data).hexdigest() != expected:
                raise RuntimeError("Source checksum mismatch: " + url)
            path.write_bytes(data)
        data = path.read_bytes()
        if record:
            downloads.append({"path": relative, "url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                              "upstreamChecksum": expected, "upstreamChecksumAlgorithm": algorithm if expected else None})
        print("Collected " + relative, flush=True)
        return data

    images = {"app": args.app, "agent": args.agent, "holmes": args.holmes}
    image_info = dict(zip(images, json.loads(subprocess.check_output(
        ["docker", "image", "inspect", *images.values()])), strict=True))
    metadata = {"version": args.version, "images": {name: info["Id"] for name, info in image_info.items()},
                "imageLabels": {name: release_labels(info["Config"]["Labels"], args.version, images[name])
                                for name, info in image_info.items()},
                "imageContent": {name: archive_identity(getattr(args, name + "_archive"), image)
                                 for name, image in images.items()}}
    metadata["alpinePackages"] = {}
    metadata["alpineReleases"] = {}
    metadata["alpineLayers"] = {}
    metadata["distributedPip"] = {}
    recipes = set()
    for name, image in images.items():
        release = docker(image, "cat", "/etc/alpine-release").decode().strip()
        if not release.startswith("3.24."):
            raise ValueError("The source collector requires the declared Alpine 3.24 runtime: " + name)
        metadata["alpineReleases"][name] = release
        runtime = apk_inventory(docker(image, "cat", "/lib/apk/db/installed").decode())
        metadata["alpinePackages"][name] = runtime
        layers, pip = distributed_layers(getattr(args, name + "_archive"), image,
                                         metadata["imageContent"][name], runtime)
        metadata["alpineLayers"][name] = layers
        metadata["distributedPip"][name] = pip
        for layer in layers:
            recipes.update((row["o"], row["c"]) for row in layer["packages"] if row.get("o"))
    for origin, commit in sorted(recipes):
        # Alpine's official GitHub mirror serves automated downloads without
        # GitLab's runner-blocking HTTP 418 challenge. Keep the installed commit.
        recipe_url = f"https://codeload.github.com/alpinelinux/aports/tar.gz/{commit}"
        snapshot = fetch(recipe_url, f"cache/aports-{commit}.tar.gz", record=False)
        filtered = io.BytesIO()
        with tarfile.open(fileobj=io.BytesIO(snapshot)) as source, tarfile.open(fileobj=filtered, mode="w:gz") as output:
            members = source.getmembers()
            locations = {member.name.rsplit("/", 1)[0] + "/" for member in members
                         if member.name.endswith(f"/{origin}/APKBUILD") and len(member.name.split("/")) == 4}
            if len(locations) != 1:
                raise RuntimeError(f"Unable to select exact Alpine recipe: {origin} at {commit}")
            prefix = locations.pop()
            for member in members:
                if member.name.startswith(prefix):
                    output.addfile(member, source.extractfile(member) if member.isfile() else None)
        raw = filtered.getvalue()
        relative = f"alpine/recipes/{origin}-{commit}.tar.gz"
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        downloads.append({"path": relative, "kind": "filtered-archive", "bytes": len(raw),
                          "sha256": hashlib.sha256(raw).hexdigest(), "retainedPrefix": prefix,
                          "derivedFrom": {"url": recipe_url, "sha256": hashlib.sha256(snapshot).hexdigest(),
                                          "bytes": len(snapshot), "commit": commit}})
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            files = {Path(member.name).name: archive.extractfile(member).read() for member in archive.getmembers() if member.isfile()}
        recipe = files["APKBUILD"].decode()
        checksums = re.search(r'sha512sums="(.*?)"', recipe, re.S)
        if not checksums:
            if re.search(r"^source=", recipe, re.M):
                raise RuntimeError("Missing Alpine source checksums: " + origin)
            # Meta packages such as alpine-release are generated entirely by
            # their preserved APKBUILD and have no external source archive.
            continue
        for digest, filename in re.findall(r"([a-f0-9]{128})\s+(\S+)", checksums.group(1)):
            if filename in files:
                if hashlib.sha512(files[filename]).hexdigest() != digest:
                    raise RuntimeError("Alpine recipe file checksum mismatch: " + filename)
            else:
                try:
                    fetch(f"https://distfiles.alpinelinux.org/distfiles/v3.24/{filename}", f"alpine/distfiles/{digest}/{filename}", digest, "sha512")
                except HTTPError as error:
                    if error.code != 404:
                        raise
                    fetch(f"https://distfiles.alpinelinux.org/distfiles/edge/{filename}", f"alpine/distfiles/{digest}/{filename}", digest, "sha512")

    release = docker(args.app, "cat", "/opt/java/openjdk/release").decode()
    metadata["javaRelease"] = release
    source_commit = re.search(r'^SOURCE="\.:git:([^" ]+)', release, re.M).group(1)
    build_commit = re.search(r'^BUILD_SOURCE="git:([^" ]+)', release, re.M).group(1)
    fetch(f"https://codeload.github.com/adoptium/jdk21u/tar.gz/{source_commit}", f"runtimes/temurin-jdk21u-{source_commit}.tar.gz")
    fetch(f"https://codeload.github.com/adoptium/temurin-build/tar.gz/{build_commit}", f"runtimes/temurin-build-{build_commit}.tar.gz")
    for name in ("agent", "holmes"):
        python_version = docker(images[name], "python", "-c", "import platform; print(platform.python_version())").decode().strip()
        python_digest = next(value.split("=", 1)[1] for value in image_info[name]["Config"]["Env"] if value.startswith("PYTHON_SHA256="))
        fetch(f"https://www.python.org/ftp/python/{python_version}/Python-{python_version}.tar.xz", f"runtimes/Python-{python_version}.tar.xz", python_digest)

    packages = json.loads(docker(args.agent, "python", "-c", "import importlib.metadata as m,json; print(json.dumps(sorted((d.metadata['Name'],d.version) for d in m.distributions(path=['/opt/dependencies']))))"))
    metadata["pythonPackages"] = packages
    python_inventory = "import importlib.metadata as m,json; print(json.dumps(sorted((d.metadata['Name'],d.version) for d in m.distributions())))"
    holmes_packages = sorted({tuple(row) for executable in ("python", "/usr/local/bin/python")
                              for row in json.loads(docker(args.holmes, executable, "-c", python_inventory))})
    metadata["holmesPythonPackages"] = holmes_packages
    wheel_only = {("Events", "0.5"), ("sqlalchemy_pytds", "1.0.2")}
    pip_sources = {("pip", version) for versions in metadata["distributedPip"].values() for version in versions}
    for name, version in sorted({tuple(row) for row in packages} | set(holmes_packages) | pip_sources):
        info = json.loads(fetch(f"https://pypi.org/pypi/{name}/{version}/json", f"indexes/pypi-{name}-{version}.json"))
        source = next((row for row in info["urls"] if row["packagetype"] == "sdist"), None)
        if source is None and (name, version) in wheel_only:
            # These permissively licensed releases provide their Python source in a universal wheel.
            source = next(row for row in info["urls"] if row["filename"].endswith("-none-any.whl"))
        if source is None:
            raise RuntimeError(f"No published Python source archive for {name} {version}")
        fetch(source["url"], "python/" + source["filename"], source["digests"]["sha256"])

    fetch(f"https://codeload.github.com/HolmesGPT/holmesgpt/tar.gz/{HOLMES_REVISION}",
          f"holmes/holmesgpt-{HOLMES_REVISION}.tar.gz")
    metadata["holmes"] = {"revision": HOLMES_REVISION, "version": HOLMES_VERSION}

    # Extract only the candidate's embedded libraries, without starting its application.
    reviewed_runtime = root / "candidate-java-original"
    if reviewed_runtime.exists():
        raise ValueError("Candidate Java legal copy already exists")
    container = subprocess.check_output(["docker", "create", args.app]).decode().strip()
    try:
        subprocess.run(["docker", "cp", container + ":/app/server.jar", str(root / "candidate.jar")], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["docker", "cp", container + ":/usr/share/causelume/licenses/java-original",
                        str(reviewed_runtime)], check=True, stdout=subprocess.DEVNULL)
    finally:
        subprocess.run(["docker", "rm", container], check=True, stdout=subprocess.DEVNULL)
    dependencies = docker(args.app, "cat", "/usr/share/causelume/licenses/java-dependencies.txt").decode()

    def retain_java_material(relative, original, evidence):
        path = root / relative
        if path.resolve() != path or not path.is_relative_to(root):
            raise ValueError("Unexpected Java legal material destination")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != original:
                raise ValueError("Existing Java legal material differs")
        else:
            with path.open("xb") as target:
                target.write(original)
        downloads.append(evidence)

    reviewed = ReviewedJavaLegal(Path(__file__).resolve().parents[2] / "deploy/licenses/java-original",
                                 reviewed_runtime, fetch, retain_java_material)
    with zipfile.ZipFile(root / "candidate.jar") as outer:
        metadata["javaPackages"] = collect_java(outer, dependencies, fetch, retain_java_material, reviewed)
    reviewed.finish()
    metadata["downloads"] = sorted({row["path"]: row for row in downloads}.values(), key=lambda row: row["path"])
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    bundle = root / f"causelume-v{args.version}-third-party-sources.zip"
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.write(manifest, "manifest.json")
        for row in metadata["downloads"]:
            archive.write(root / row["path"], row["path"])
    with zipfile.ZipFile(bundle) as archive:
        if invalid := archive.testzip():
            raise RuntimeError("Source bundle contains a corrupt member: " + invalid)
    return bundle, metadata["images"]


if __name__ == "__main__":
    main()
