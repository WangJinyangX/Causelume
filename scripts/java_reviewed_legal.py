"""Exact upstream legal supplements for reviewed runtime artifacts only."""
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlparse

from java_source_materials import CENTRAL, checked_zip, coordinate_parts, material, safe_parts, verify_pom


DIGEST = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
PREFIX = "java/reviewed-original/"
SHADED_FAMILY = ("io.prometheus", "prometheus-metrics-exposition-formats")
RELEASE_HOSTS = {"raw.githubusercontent.com", "api.bitbucket.org"}
AUTHORITY_HOSTS = {"www.eclipse.org", "eclipse.org", "www.gnu.org", "gnu.org"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate reviewed legal catalog key")
        result[key] = value
    return result


def coordinate(value):
    return coordinate_parts(*value.split(":"))


def verified_files(directory, expected):
    paths, normalized = set(), set()
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError("Symlink in reviewed legal directory")
        if not path.is_file() and not path.is_dir():
            raise ValueError("Unexpected reviewed Java legal file type")
        if path.is_file():
            relative = path.relative_to(directory).as_posix()
            safe_parts(relative.split("/"))
            canonical = unicodedata.normalize("NFC", relative).casefold()
            if canonical in normalized:
                raise ValueError("Conflicting reviewed Java legal path")
            normalized.add(canonical)
            paths.add(relative)
    if paths != expected:
        raise ValueError("Reviewed legal directory files differ from catalog")


class ReviewedJavaLegal:
    def __init__(self, source_directory, runtime_directory, fetch, retain):
        self.fetch, self.retain = fetch, retain
        if Path(source_directory).is_symlink() or Path(runtime_directory).is_symlink():
            raise ValueError("Symlink in reviewed Java legal root")
        self.source = Path(source_directory).resolve(strict=True)
        runtime = Path(runtime_directory).resolve(strict=True)
        catalog_bytes = (self.source / "catalog.json").read_bytes()
        if catalog_bytes != (runtime / "catalog.json").read_bytes():
            raise ValueError("Runtime Java legal catalog differs from reviewed source")
        catalog = json.loads(catalog_bytes, object_pairs_hook=unique_object)
        if (set(catalog) != {"schemaVersion", "documents", "artifacts"} or catalog["schemaVersion"] != 1
                or not isinstance(catalog["documents"], dict) or not isinstance(catalog["artifacts"], dict)):
            raise ValueError("Unexpected reviewed legal catalog schema")
        self.documents, self.artifacts = catalog["documents"], catalog["artifacts"]
        verified_files(self.source, set(self.documents) | {"catalog.json"})
        verified_files(runtime, set(self.documents) | {"catalog.json"})
        self.originals = {}
        for relative, evidence in self.documents.items():
            safe_parts(relative.split("/"))
            raw = (self.source / relative).read_bytes()
            text = raw.decode("utf-8")
            uri = urlparse(evidence["url"])
            kind = evidence["sourceKind"]
            if (kind not in {"upstream-release-original", "designated-license-authority-copy"}
                    or uri.scheme != "https" or uri.username or uri.password or uri.query or uri.fragment
                    or uri.hostname not in (RELEASE_HOSTS if kind == "upstream-release-original" else AUTHORITY_HOSTS)
                    or (kind == "upstream-release-original" and (not COMMIT.fullmatch(evidence.get("commit", ""))
                        or evidence["commit"] not in uri.path.split("/")))
                    or ("gitBlobSha1" in evidence and hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest() != evidence["gitBlobSha1"])
                    or not text.strip() or any(unicodedata.category(c) == "Cc" and c not in "\r\n\t\f" for c in text)
                    or len(raw) != evidence["bytes"] or hashlib.sha256(raw).hexdigest() != evidence["sha256"]
                    or raw != (runtime / relative).read_bytes()):
                raise ValueError("Reviewed original Java legal text or runtime copy differs")
            self.originals[relative] = raw
        self.families, used = set(), set()
        for key, row in self.artifacts.items():
            fields = coordinate(key)
            family = (fields["groupId"], fields["artifactId"])
            if family in self.families:
                raise ValueError("Multiple reviewed Java legal versions for one artifact")
            self.families.add(family)
            values = row["sha256"]
            docs = row["documents"]
            identity = row["sourceIdentity"]
            if (set(values) != {"binary", "pom", "source"} or any(not DIGEST.fullmatch(x) for x in values.values())
                    or not COMMIT.fullmatch(row["releaseCommit"]) or not isinstance(docs, list) or not docs
                    or len(set(docs)) != len(docs) or not set(docs) <= set(self.documents)
                    or not any(type(x) is int and x > 0 for x in identity.values())
                    or (family == SHADED_FAMILY) != ("shaded" in row)):
                raise ValueError("Incomplete reviewed Java artifact identity or original legal materials")
            if family == SHADED_FAMILY:
                self.shaded_legal(row)
            used.update(docs)
        if used != set(self.documents):
            raise ValueError("Unbound reviewed Java legal document")
        self.seen = set()
        self.retain(PREFIX + "catalog.json", catalog_bytes,
                    {"path": PREFIX + "catalog.json", "kind": "reviewed-java-legal-catalog",
                     "bytes": len(catalog_bytes), "sha256": hashlib.sha256(catalog_bytes).hexdigest()})

    def shaded_legal(self, artifact):
        shaded = artifact["shaded"]
        reference = shaded.get("legalDocument")
        if (shaded.get("declaredLicense") != "BSD-3-Clause"
                or not isinstance(reference, dict) or set(reference) != {"path", "sha256"}
                or reference["path"] != "Protobuf/LICENSE"
                or reference["path"] not in artifact["documents"]):
            raise ValueError("Missing independently reviewed shaded dependency license")
        evidence = self.documents.get(reference["path"])
        if (not evidence or reference["sha256"] != evidence["sha256"]
                or evidence["sourceKind"] != "upstream-release-original"
                or evidence.get("commit") != shaded["releaseCommit"]
                or evidence.get("originalPath") != "LICENSE"
                or evidence["url"] != "https://raw.githubusercontent.com/protocolbuffers/protobuf/"
                    + shaded["releaseCommit"] + "/LICENSE"):
            raise ValueError("Reviewed shaded dependency legal document identity differs")
        return {**evidence, "path": PREFIX + reference["path"],
                "kind": "reviewed-original-java-legal-text"}

    def apply(self, row, source_raw):
        family = (row["groupId"], row["artifactId"])
        if family not in self.families:
            if family == SHADED_FAMILY:
                raise ValueError("Shaded Prometheus source requires exact reviewed upstream materials")
            return
        key = ":".join((*family, row["version"]))
        expected = self.artifacts.get(key)
        if expected is None or key in self.seen or any(row[k]["sha256"] != expected["sha256"][k] for k in ("binary", "pom", "source")):
            raise ValueError("Reviewed Java artifact requires renewed exact identity review")
        self.seen.add(key)
        shaded_legal = self.shaded_legal(expected) if "shaded" in expected else None
        for relative in expected["documents"]:
            path = PREFIX + relative
            evidence = {**self.documents[relative], "path": path, "kind": "reviewed-original-java-legal-text"}
            self.retain(path, self.originals[relative], evidence)
            if shaded_legal and path == shaded_legal["path"]:
                # This original belongs independently to the relocated dependency.
                continue
            row["legalMaterials"].append(evidence)
        row["reviewedLegalIdentity"] = {k: expected[k] for k in ("releaseCommit", "declaredLicense", "sourceIdentity")}
        for k in ("distributionChoice", "editionEvidence"):
            if k in expected:
                row["reviewedLegalIdentity"][k] = expected[k]
        if "shaded" in expected:
            row["shadedDependency"] = self.shaded(expected["shaded"], source_raw, shaded_legal)

    def finish(self):
        if self.seen != set(self.artifacts):
            raise ValueError("Reviewed Java legal catalog no longer matches embedded artifacts")

    def exact_maven_material(self, key, suffix, expected):
        fields = coordinate(key)
        group, artifact, version = (fields[k] for k in ("groupId", "artifactId", "version"))
        relative = f"java/shaded/{group}/{artifact}-{version}{suffix}"
        url = CENTRAL + f"{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}{suffix}"
        raw, evidence = material(self.fetch, url, relative)
        if evidence["sha256"] != expected:
            raise ValueError("Reviewed shaded upstream Maven material differs")
        if suffix == ".pom":
            verify_pom(raw, fields)
        return raw, evidence

    def shaded(self, expected, source_raw, legal):
        # The exact reviewed source classifier contains relocated Protobuf Java
        # sources. The separately distributed original is not a claim about
        # equality between the upstream binary and the shaded binary.
        required = {"coordinate", "sourceSha256", "pomSha256", "releaseCommit", "relocatedPrefix", "originalPrefix", "javaMembers", "parentPoms", "declaredLicense", "legalDocument"}
        if (set(expected) != required or not COMMIT.fullmatch(expected["releaseCommit"])
                or not DIGEST.fullmatch(expected["sourceSha256"]) or not DIGEST.fullmatch(expected["pomSha256"])
                or type(expected["javaMembers"]) is not int or expected["javaMembers"] <= 0
                or not expected["parentPoms"] or any(not DIGEST.fullmatch(x) for x in expected["parentPoms"].values())):
            raise ValueError("Incomplete reviewed shaded-source identity")
        original, source = self.exact_maven_material(expected["coordinate"], "-sources.jar", expected["sourceSha256"])
        _, pom = self.exact_maven_material(expected["coordinate"], ".pom", expected["pomSha256"])
        parents = {key: self.exact_maven_material(key, ".pom", digest)[1] for key, digest in expected["parentPoms"].items()}
        prefix, original_prefix = expected["relocatedPrefix"], expected["originalPrefix"]
        for value in (prefix, original_prefix):
            if not value.endswith("/"):
                raise ValueError("Invalid reviewed relocation prefix")
            safe_parts(value[:-1].split("/"))
        count = 0
        with checked_zip(source_raw) as shaded, checked_zip(original) as upstream:
            if len(set(shaded.namelist())) != len(shaded.namelist()) or len(set(upstream.namelist())) != len(upstream.namelist()):
                raise ValueError("Duplicate shaded source archive member")
            for name in shaded.namelist():
                if not name.startswith(prefix) or not name.endswith(".java"):
                    continue
                safe_parts(name.split("/"))
                original_name = original_prefix + name[len(prefix):]
                value = shaded.read(name).replace(prefix[:-1].replace("/", ".").encode(), original_prefix[:-1].replace("/", ".").encode())
                value = value.replace(prefix[:-1].encode(), original_prefix[:-1].encode())
                if original_name not in upstream.namelist() or value != upstream.read(original_name):
                    raise ValueError("Reviewed relocated Java source differs from official upstream")
                count += 1
        if count != expected["javaMembers"]:
            raise ValueError("Reviewed relocated Java source scope differs")
        return {"coordinate": expected["coordinate"], "releaseCommit": expected["releaseCommit"],
                "declaredLicense": expected["declaredLicense"], "legalMaterials": [legal],
                "source": source, "pom": pom, "parentPoms": parents, "relocation": {"from": original_prefix, "to": prefix, "matchedJavaMembers": count},
                "binding": "exact original source and verified relocation; not an upstream binary equivalence claim"}
