"""Collect exact Maven release sources and original legal text for embedded JARs."""
import hashlib
import io
from pathlib import PurePosixPath
import re
import unicodedata
from urllib.error import HTTPError
import xml.etree.ElementTree as ET
import zipfile


CENTRAL = "https://repo.maven.apache.org/maven2/"
PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\Z")
LEGAL_NAME = re.compile(r"(?:^|[._-])(?:license|licence|notice|copying|copyright)(?:$|[._-])", re.I)
PROGRAM_SUFFIXES = {".class", ".java", ".xsb", ".js", ".ts", ".kt", ".scala", ".groovy", ".py", ".jar", ".zip"}
LEGAL_DIRECTORIES = {"license", "licenses", "notice", "notices"}
LEGAL_TEXT_SUFFIXES = {"", ".txt", ".text", ".md", ".rst", ".adoc", ".html", ".htm", ".license", ".licence", ".notice"}


def safe_parts(parts):
    if any(not part or part in (".", "..") or part.endswith((".", " "))
           or any(c in '<>:"\\|?*' or unicodedata.category(c) == "Cc" for c in part)
           or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", part.split(".")[0].rstrip().upper())
           for part in parts):
        raise ValueError("Unsafe Java material path")


def coordinate_parts(group, artifact, version):
    if not all(PART.fullmatch(value) for value in (group, artifact, version)) or any(not PART.fullmatch(value) for value in group.split(".")):
        raise ValueError("Invalid Maven coordinate")
    safe_parts((group, artifact, version))
    return {"groupId": group, "artifactId": artifact, "version": version}


def coordinates(dependencies):
    result = {}
    for group, artifact, version in re.findall(r"^\s*([\w.-]+):([\w.-]+):jar:([^:\s]+):(?:compile|runtime)", dependencies, re.M):
        coordinate = coordinate_parts(group, artifact, version)
        filename = f"{artifact}-{version}.jar"
        if filename in result and result[filename] != coordinate:
            raise ValueError("Ambiguous resolved Maven coordinates")
        result[filename] = coordinate
    return result


def checked_zip(raw):
    archive = zipfile.ZipFile(io.BytesIO(raw))
    if not archive.namelist() or archive.testzip() is not None:
        archive.close()
        raise ValueError("Empty or corrupt Java archive")
    return archive


def original_notices(archive):
    destinations = {}
    files = set()
    for member in archive.infolist():
        path = PurePosixPath(member.filename)
        suffix = path.suffix.lower()
        # Original texts may use the license name rather than the word LICENSE
        # as a basename (e.g. META-INF/licenses/Apache-2.0.txt). Limit this
        # directory rule to explicit legal directories and text-like suffixes.
        legal_directory = any(part.casefold() in LEGAL_DIRECTORIES for part in path.parts[:-1])
        directory_text = legal_directory and (suffix in LEGAL_TEXT_SUFFIXES or re.fullmatch(r"\.[0-9]+", suffix))
        if member.is_dir() or suffix in PROGRAM_SUFFIXES or not (LEGAL_NAME.search(path.name) or directory_text):
            continue
        parts = member.filename.split("/")
        safe_parts(parts)
        raw = archive.read(member)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if not text.strip() or any(unicodedata.category(c) == "Cc" and c not in "\r\n\t\f" for c in text):
            continue
        normalized = tuple(unicodedata.normalize("NFC", part).casefold() for part in parts)
        for depth in range(1, len(parts) + 1):
            key, spelling = normalized[:depth], tuple(parts[:depth])
            if key in destinations and destinations[key] != spelling:
                raise ValueError("Conflicting Java legal material paths")
            destinations[key] = spelling
        if normalized in files:
            raise ValueError("Duplicate Java legal material path")
        files.add(normalized)
        yield member.filename, raw


def official_checksum(fetch, url, relative):
    # Only a definitive 404 allows a weaker published checksum.
    for algorithm, width in (("sha256", 64), ("sha512", 128), ("sha1", 40)):
        try:
            raw = fetch(url + "." + algorithm, relative + "." + algorithm, refresh=True)
        except HTTPError as error:
            if error.code != 404:
                raise
            continue
        text = raw.decode("ascii").strip()
        match = re.fullmatch(rf"([0-9a-fA-F]{{{width}}})(?:[ \t]+\*?{re.escape(url.rsplit('/', 1)[1])})?", text)
        if not match:
            raise ValueError("Malformed official Maven checksum")
        return algorithm, match.group(1).lower()
    raise ValueError("No official Maven checksum for " + relative)


def describe(raw, relative, algorithm, checksum):
    return {"path": relative, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "upstreamChecksumAlgorithm": algorithm, "upstreamChecksum": checksum}


def material(fetch, url, relative):
    algorithm, checksum = official_checksum(fetch, url, relative)
    raw = fetch(url, relative, checksum, algorithm)
    if hashlib.new(algorithm, raw).hexdigest() != checksum:
        raise ValueError("Official Maven material checksum mismatch")
    return raw, describe(raw, relative, algorithm, checksum)


def verify_pom(raw, fields):
    project = ET.fromstring(raw)
    namespace = "{http://maven.apache.org/POM/4.0.0}"
    if project.tag == "project":
        namespace = ""
    if project.tag != namespace + "project":
        raise ValueError("Unexpected official Maven POM root")
    actual = {"artifactId": project.findtext(namespace + "artifactId")}
    for key in ("groupId", "version"):
        actual[key] = project.findtext(namespace + key) or project.findtext(namespace + "parent/" + namespace + key)
    if actual != fields:
        raise ValueError("Official Maven POM coordinate differs or requires exact review")


def collect_java(outer, dependencies, fetch, retain, reviewed=None):
    resolved = coordinates(dependencies)
    inventory = []
    seen = set()
    missing = []
    for entry in outer.infolist():
        if not entry.filename.startswith("BOOT-INF/lib/") or not entry.filename.endswith(".jar"):
            continue
        filename = entry.filename.removeprefix("BOOT-INF/lib/")
        safe_parts((filename,))
        if "/" in filename or filename.casefold() in seen:
            raise ValueError("Duplicate or nested embedded Java library")
        seen.add(filename.casefold())
        fields = resolved.get(filename)
        if fields is None and (match := re.fullmatch(r"spring-boot-jarmode-tools-(.+)\.jar", filename)):
            fields = coordinate_parts("org.springframework.boot", "spring-boot-jarmode-tools", match.group(1))
        if fields is None:
            raise ValueError("Missing resolved Maven coordinate for embedded JAR")
        group, artifact, version = (fields[key] for key in ("groupId", "artifactId", "version"))
        relative = f"java/{group}/{artifact}-{version}"
        url = CENTRAL + f"{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}"
        binary = outer.read(entry)
        algorithm, checksum = official_checksum(fetch, url + ".jar", relative + ".jar")
        if hashlib.new(algorithm, binary).hexdigest() != checksum:
            raise ValueError("Embedded Maven binary checksum differs from official release")
        if algorithm == "sha1":
            official = fetch(url + ".jar", "cache/" + relative + ".jar", checksum, algorithm, record=False, refresh=True)
            if hashlib.sha256(official).digest() != hashlib.sha256(binary).digest():
                raise ValueError("Embedded Maven binary bytes differ from official release")
        pom_raw, pom = material(fetch, url + ".pom", relative + ".pom")
        verify_pom(pom_raw, fields)
        source_raw, source = material(fetch, url + "-sources.jar", relative + "-sources.jar")
        row = {**fields, "embeddedPath": entry.filename, "binary": describe(binary, entry.filename, algorithm, checksum),
               "pom": pom, "source": source, "legalMaterials": []}
        for kind, raw in (("binary", binary), ("source", source_raw)):
            with checked_zip(raw) as archive:
                for name, original in original_notices(archive):
                    path = relative + f"/legal/{kind}/" + name
                    evidence = {"path": path, "archiveMember": name, "archiveSha256": hashlib.sha256(raw).hexdigest(),
                                "bytes": len(original), "sha256": hashlib.sha256(original).hexdigest(),
                                "kind": "original-java-legal-text"}
                    retain(path, original, evidence)
                    row["legalMaterials"].append(evidence)
        if reviewed is not None:
            reviewed.apply(row, source_raw)
        elif group == "io.prometheus" and artifact == "prometheus-metrics-exposition-formats":
            raise ValueError("Shaded Prometheus source requires exact reviewed upstream materials")
        if not row["legalMaterials"]:
            missing.append(f"{group}:{artifact}:{version}")
        inventory.append(row)
    if not inventory:
        raise ValueError("No embedded Java runtime libraries")
    if missing:
        raise ValueError("Original Java legal text requires exact upstream review: " + ", ".join(missing))
    return inventory
