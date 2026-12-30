"""Capture the actual release runner's base images, build targets and COPY inputs."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from candidate_metadata import COMPONENTS, PREFIX, SCANNER_VERSION, SCOPE
from image_identity import archive_identity

ROOT = Path(__file__).resolve().parents[2]
SCANNER = "aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36"
RECIPES = {
    "app": ("backend", ".", ("build-base", "build", "runtime-base")),
    "agent": ("agent", ".", ("python", "dependencies", "stdlib")),
    "holmes": ("deploy/holmes", ".", ("holmes-system", "holmes-dependencies", "holmes-runtime")),
    "example": ("deploy/observability/example", "deploy/observability/example", ("build-base", "build", "runtime-base")),
    "backup": ("deploy/backup", "deploy/backup", ("backup-tools",)),
}
BASES = {"maven": "maven", "eclipse-temurin": "jre", "python": "python",
         "robustadev/holmes": "holmes", "restic/restic": "restic", "postgres": "postgres"}
CHAINS = (
    ("base-maven", "app-build-base", "app-build"),
    ("base-maven", "example-build-base", "example-build"),
    ("base-jre", "app-runtime-base", "app"),
    ("base-jre", "example-runtime-base", "example"),
    ("base-python", "agent-python", "agent-dependencies"),
    ("agent-python", "agent-stdlib", "agent"),
    ("base-holmes", "holmes-system", "holmes-dependencies", "holmes-runtime"),
    ("base-postgres", "backup-tools", "backup"),
)
COPIES = (
    ("app-build", "/src/server.jar", "app", "/app/server.jar"),
    ("app-build", "/src/runtime-dependencies.txt", "app", "/usr/share/causelume/licenses/java-dependencies.txt"),
    ("agent-dependencies", "/opt/dependencies", "agent", "/opt/dependencies"),
    ("example-build", "/src/target/observation-example-1.0.jar", "example", "/app/example.jar"),
    ("base-restic", "/usr/bin/restic", "backup", "/usr/local/bin/restic"),
    ("holmes-runtime", "/", "holmes", "/"),
)
SERVICES = ("prometheus", "alertmanager", "loki", "alloy", "mail", "query-gateway")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def plan(helpers=False):
    images = {}
    for name, (folder, context, targets) in RECIPES.items():
        if helpers and name in COMPONENTS:
            continue
        recipe = ROOT / folder / "Dockerfile"
        for ref in re.findall(r"^FROM (\S+)", recipe.read_text(), re.M):
            if ref == "scratch" or ref in targets:
                continue
            if not re.fullmatch(r".+@sha256:[a-f0-9]{64}", ref):
                raise ValueError("Unexpected base or stage in " + folder)
            key = "base-" + BASES[ref.split(":")[0]]
            if images.setdefault(key, ref) != ref:
                raise ValueError("Diverging base " + key)
        for target in targets:
            images[name + "-" + target.removeprefix(name + "-")] = (recipe, context, target)
        images[name] = None if name in COMPONENTS else (recipe, context, None)
    chains, copies = relationships(helpers)
    if set(images) != {n for chain in chains for n in chain} | {n for edge in copies for n in edge[::2]}:
        raise ValueError("Incomplete build coverage")
    return images


def relationships(helpers):
    if not helpers:
        return CHAINS, COPIES
    return ([chain for chain in CHAINS if chain[-1].startswith(("example", "backup"))],
            [edge for edge in COPIES if edge[2] in ("example", "backup")])


def tag(name, source):
    if name in COMPONENTS:
        return PREFIX + name + ":" + source
    return "causelume-evidence-" + name + ":local"


def prepare(source, helpers=False):
    for name, spec in plan(helpers).items():
        if isinstance(spec, str):
            docker("pull", "--platform", "linux/amd64", spec)
            docker("tag", spec, tag(name, source))
        elif spec:
            recipe, context, target = spec
            args = ["--target", target] if target else []
            subprocess.run(["docker", "build", "-f", recipe, *args, "-t", tag(name, source), context],
                           cwd=ROOT, check=True)


def tree_digest(stream, root=False):
    files = {}
    with tarfile.open(fileobj=stream, mode="r|*") as tar:
        for item in tar:
            if item.isfile():
                content = hashlib.file_digest(tar.extractfile(item), "sha256").hexdigest()
            elif item.issym() or item.islnk():
                content = "link:" + item.linkname
            else:
                continue
            path = item.name.removeprefix("./") if root else item.name.partition("/")[2]
            if path in files:
                raise ValueError("Duplicate copy entry")
            files[path] = [item.mode, content]
    if not files:
        raise ValueError("Empty copy input")
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def filesystem(image, path):
    container = docker("create", "--network", "none", "--entrypoint", "/bin/true", image)
    try:
        with subprocess.Popen(["docker", "cp", container + ":" + path, "-"], stdout=subprocess.PIPE) as proc:
            result = tree_digest(proc.stdout, root=path == "/")
            if proc.wait():
                raise ValueError("Failed to read " + path)
            return result
    finally:
        docker("rm", "-v", container)


def maven_inputs(image):
    listing = docker("run", "--rm", "--network", "none", "--read-only", "--entrypoint", "sh", image,
                     "-ec", "cd /src/maven-repository && find . -type f "
                     r"\( -name '*.jar' -o -name '*.pom' \) -exec sha256sum {} +")
    entries = {}
    for line in listing.splitlines():
        checksum, path = line.split("  ./", 1)
        if not re.fullmatch("[0-9a-f]{64}", checksum) or path in entries:
            raise ValueError("Invalid Maven input")
        entries[path] = checksum
    if not all(any(name.endswith(ext) for name in entries) for ext in (".jar", ".pom")):
        raise ValueError("Missing Maven inputs")
    return entries


def verify_layers(images, chains=CHAINS):
    for chain in chains:
        for parent, child in zip(chain, chain[1:]):
            layers = images[parent]["identity"]["diffIds"]
            if not layers or images[child]["identity"]["diffIds"][:len(layers)] != layers:
                raise ValueError("Stage does not descend from " + parent)


def inventory(name, report, identity):
    meta = report["Metadata"]
    if (report["Trivy"]["Version"] != SCANNER_VERSION or report["ArtifactType"] != "container_image"
            or identity["os"] != "linux" or identity["architecture"] != "amd64"
            or meta["ImageID"] != identity["configDigest"] or meta["DiffIDs"] != identity["diffIds"]):
        raise ValueError("Report and build identity differ")
    counts = {key: sum(len(row.get(key, [])) for row in report["Results"])
              for key in ("Packages", "Vulnerabilities", "Secrets", "Licenses")}
    types = {row.get("Type") for row in report["Results"] if row.get("Packages")}
    if name in SERVICES or name in ("base-restic", "base-postgres", "backup-tools", "backup"):
        required = {"gobinary"}
    elif name == "agent-stdlib":
        required = set()
    elif name.startswith(("agent", "holmes")) or name in ("base-python", "base-holmes"):
        required = {"python-pkg"}
    elif name in ("base-jre", "app-runtime-base", "example-runtime-base"):
        required = set()
    else:
        required = {"jar"}
    # The official Prometheus and Alertmanager images have no OS package inventory.
    if name not in ("prometheus", "alertmanager") and not any(
            row.get("Class") == "os-pkgs" and row.get("Packages") for row in report["Results"]):
        raise ValueError("Missing system package inventory for " + name)
    if not required <= types:
        raise ValueError("Incomplete language inventory for " + name)
    for row in report["Results"]:
        for package in row.get("Packages", []):
            if not package.get("Name") or (not package.get("Version") and row["Type"] != "gobinary"):
                raise ValueError("Invalid package entry for " + name)
    return counts


def context(source):
    recipes = {name: ROOT / folder / "Dockerfile" for name, (folder, _, _) in RECIPES.items()}
    pip = re.search(r"([a-f0-9]{64})  /tmp/causelume-build-pip.whl", recipes["holmes"].read_text())
    if not pip or "#sha256=" + pip[1] not in recipes["agent"].read_text():
        raise ValueError("Expected the same pinned pip wheel for both Python builds")
    return {"source": source, "run": os.environ["GITHUB_RUN_ID"], "attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "scanner": SCANNER, "pipWheel": pip[1], "recipes": {name: digest(path) for name, path in recipes.items()}}


def acceptance_images(receipt, production):
    databases = {"postgres", "restore-postgres"}
    if set(receipt) != set(SERVICES) | databases:
        raise ValueError("Incomplete acceptance receipt")
    expected = plan()["base-postgres"]
    for name in databases:
        if receipt[name] != expected or production[name]["image"] != expected:
            raise ValueError("PostgreSQL image differs for " + name)
    return {name: receipt[name] for name in SERVICES}


def collect(directory, source, helpers=False):
    output = directory / "build-reports"
    output.mkdir()
    result = {**context(source), "images": {}, "copies": [], "maven": {}}
    production = json.loads(docker("compose", "--project-directory", str(ROOT), "--env-file",
                                   "deploy/compose/production.env.example", "-f", "deploy/compose/production.yaml",
                                   "--profile", "restore", "config", "--format", "json"))["services"]
    services = acceptance_images(json.loads((directory / "acceptance-images.json").read_bytes()), production)
    for name, ref in services.items():
        if not re.fullmatch(r"[a-z0-9./:_-]+@sha256:[0-9a-f]{64}", ref):
            raise ValueError("Unpinned acceptance service")
        docker("tag", ref, tag(name, source))
    trivy = ["run", "--rm", "-v", str(directory / "trivy-cache") + ":/root/.cache/trivy",
             "-v", str(directory) + ":/scan", SCANNER]
    # Only the candidate runner already populated both databases during the strict scans.
    if helpers:
        docker(*trivy, "image", "--download-db-only")
        docker(*trivy, "image", "--download-java-db-only")
    result["version"] = docker(*trivy, "--version")
    for name, spec in (plan(helpers) | services).items():
        (output / "progress.json").write_text(json.dumps({**result, "checking": name}, indent=2))
        image = tag(name, source)
        archive = directory / (name + ".tar")
        if name not in COMPONENTS:
            docker("save", "-o", str(archive), image)
        identity = archive_identity(archive, image)
        if identity["diffIds"] != json.loads(docker("image", "inspect", "--format", "{{json .RootFS.Layers}}", image)):
            raise ValueError("Runner image changed for " + name)
        report = output / (name + ".json")
        bill = output / (name + ".cdx.json")
        if name in ("app-build", "example-build"):
            result["maven"][name] = maven_inputs(image)
        docker(*trivy, "image", "--input", "/scan/" + archive.name, "--skip-db-update", "--skip-java-db-update",
               "--cache-backend", "memory",
               "--offline-scan", "--scanners", "vuln,secret,license", "--list-all-pkgs", "--format", "json",
               "--severity", ",".join(SCOPE["severities"]), "--output", "/scan/build-reports/" + report.name)
        counts = inventory(name, json.loads(report.read_bytes()), identity)
        docker(*trivy, "convert", "--format", "cyclonedx", "--output", "/scan/build-reports/" + bill.name,
               "/scan/build-reports/" + report.name)
        if not json.loads(bill.read_bytes()).get("components"):
            raise ValueError("Missing bill of materials for " + name)
        result["images"][name] = {"reference": spec if isinstance(spec, str) else image, "identity": identity,
                                  "archive": digest(archive), "counts": counts}
        if name not in COMPONENTS:
            archive.unlink()
    (output / "progress.json").write_text(json.dumps({**result, "checking": "copies"}, indent=2))
    chains, copies = relationships(helpers)
    verify_layers(result["images"], chains)
    for parent, src, child, dst in copies:
        content = filesystem(tag(parent, source), src)
        if content != filesystem(tag(child, source), dst):
            raise ValueError("File content differs between " + parent + " and " + child)
        result["copies"].append([parent, src, child, dst, content])
    (output / "run.json").write_text(json.dumps(result, indent=2) + "\n")


def encrypt(archive, encrypted):
    with tempfile.TemporaryDirectory() as tmp:
        pem = Path(tmp) / "recipient.pem"
        pem.write_bytes(base64.b64decode(os.environ["EVIDENCE_CERTIFICATE"], validate=True))
        subprocess.run(["openssl", "x509", "-in", pem, "-checkend", "3600", "-noout"], check=True)
        subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-outform", "DER", "-aes-256-gcm",
                        "-in", archive, "-out", encrypted, "-recip", pem, "-keyopt", "rsa_padding_mode:oaep"], check=True)
        return digest(pem)


def seal(directory, source, helpers=False):
    # Explicitly include only the reports. Never archive runner state or the checkout.
    output = directory / "build-reports"
    files = [] if helpers else [directory / (n + suffix) for n in COMPONENTS for suffix in ("-scan.json", "-scan.exit")]
    files.extend(output / (n + suffix) for n in (*plan(helpers), *SERVICES) for suffix in (".json", ".cdx.json"))
    files.append(output / "progress.json")
    files.append(output / "run.json")
    available = {f.name: digest(f) for f in files if f.is_file() and not f.is_symlink()}
    index = {**context(source), "sha256": available}
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "reports.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            for f in files:
                if f.name in available:
                    tar.add(f, arcname=f.name, recursive=False)
        encrypted = directory / "build-reports.cms"
        index["recipient"] = encrypt(archive, encrypted)
        index["encrypted"] = digest(encrypted)
    (directory / "build-index.json").write_text(json.dumps(index, indent=2) + "\n")


def verify(directory, source, run, helpers=False):
    index = json.loads((directory / "build-index.json").read_bytes())
    expected = {"run.json", "progress.json"}
    expected.update(n + suffix for n in (*plan(helpers), *SERVICES) for suffix in (".json", ".cdx.json"))
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    if not helpers:
        attempt = os.environ.get("CANDIDATE_ATTEMPT", attempt)
        expected.update(n + suffix for n in COMPONENTS for suffix in ("-scan.json", "-scan.exit"))
        receipt = json.loads((directory / "candidate-metadata.json").read_bytes())["reports"]
        for name in COMPONENTS:
            if index["sha256"].get(name + "-scan.json") != receipt[name]["reportSha256"]:
                raise ValueError("Release scan differs from candidate receipt")
    current = context(source)
    if (index["source"] != source or index["run"] != run or index["scanner"] != SCANNER
            or index["pipWheel"] != current["pipWheel"] or not re.fullmatch("[a-f0-9]{64}", index["recipient"])
            or index["attempt"] != attempt
            or any(not re.fullmatch("[a-f0-9]{64}", v) for v in index["sha256"].values())
            or index["recipes"] != current["recipes"] or set(index["sha256"]) != expected
            or index["encrypted"] != digest(directory / "build-reports.cms")):
        raise ValueError("Incomplete or mismatched build evidence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "collect", "seal", "verify"))
    parser.add_argument("--helpers", action="store_true", help="Only the promotion runner's acceptance builds")
    parser.add_argument("--directory", type=Path, default=Path("/tmp"))
    parser.add_argument("--run-id", default=os.environ["GITHUB_RUN_ID"])
    args = parser.parse_args()
    source = os.environ["GITHUB_SHA"]
    if args.action == "prepare":
        with tempfile.TemporaryDirectory() as tmp:
            encrypt(Path(__file__), Path(tmp) / "check.cms")
        prepare(source, args.helpers)
    elif args.action == "collect":
        collect(args.directory, source, args.helpers)
    elif args.action == "seal":
        seal(args.directory, source, args.helpers)
    else:
        verify(args.directory, source, args.run_id, args.helpers)


if __name__ == "__main__":
    main()
