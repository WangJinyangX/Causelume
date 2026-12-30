# Image licenses and corresponding sources

Causelume source is MIT licensed. This does not relicense the runtime, operating
system, or dependencies. No third-party source is modified by Causelume. The
Dockerfiles remove build/package-management files and apply the documented
Alpine runtime package updates; the upstream package patches and build recipes are
included in the source bundle.

The release matching the image's `org.opencontainers.image.version` label provides
`causelume-v<VERSION>-third-party-sources.zip` alongside the application source ZIP:

https://github.com/WangJinyangX/Causelume/releases

For the historical v1.4.0 release, download the
[v1.4.0 corresponding source ZIP](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/causelume-v1.4.0-third-party-sources.zip)
and verify it against
[v1.4.0 SHA256SUMS](https://github.com/WangJinyangX/Causelume/releases/download/v1.4.0/SHA256SUMS).

The bundle's `manifest.json` binds the collected sources to the actual app, agent and Holmes image IDs and records each download URL, size, SHA-256, and available
upstream checksum. It includes Alpine recipes and patches for the package versions in every
distributed layer, including versions replaced during a later upgrade. The manifest lists these
inventories separately from the final runtime and records pip distributions retained in lower layers.
The bundle includes distfiles grouped by SHA-512, the Temurin OpenJDK
source and build scripts at their recorded commits, CPython source, and the
Java/Python application dependencies' source archives. For Holmes it also includes the exact upstream HolmesGPT snapshot and its third-party runtime sources. `SHA256SUMS` in the same
release checks both source ZIPs. The archive is provided with the binary release
so access does not depend on the future availability of an upstream URL.

Alpine recipes come from the distribution's official GitHub mirror at
https://github.com/alpinelinux/aports using each installed package's exact source
commit. Only the matching package recipe directory is retained from each Git snapshot, preserving its
archive metadata and file modes. The manifest records the original snapshot URL,
commit and SHA-256 separately from the filtered recipe archive's SHA-256; the
unrelated package directories and download cache are not bundled.

License and copyright locations inside the images:

- Project: `/usr/share/causelume/licenses/LICENSE` and `THIRD_PARTY_NOTICES.md`.
- Temurin: `/opt/java/openjdk/legal/`, `/opt/java/openjdk/NOTICE`, and
  `/opt/java/openjdk/release`. OpenJDK uses GPL-2.0 with the Classpath Exception
  (and the notices for its third-party components).
- Java libraries: `META-INF/LICENSE*`, `NOTICE*` and license directories inside
  the nested dependency JARs in `/app/server.jar`; corresponding POMs, full source JARs,
  published checksums and original legal text from the binary/source archives are in the source bundle.
  The collector verifies each actual embedded binary against its official Maven release,
  additionally compares the full official binary when only SHA-1 is published, and
  records SHA-256 and original checksum algorithm separately. A missing original legal
  text requires exact upstream review. The reviewed Java catalog in `java-original/` binds each supplemented artifact
  to its actual embedded binary, official POM and source-classifier SHA-256. Original release legal text and the
  explicitly designated license-authority copies are included in both the app image and its corresponding source
  bundle; the collector requires their bytes to match. Unknown or changed identities still fail. The reviewed
  Prometheus exposition-formats artifact also includes relocated Protobuf source; its exact original Protobuf
  source, POM, parent POMs and BSD license are retained, with source relocation correspondence verified (not binary
  equivalence). These receipts do not determine per-file licensing. For dual-licensed libraries,
  Causelume distributes Logback under EPL-2.0, H2 under MPL-2.0, and Jakarta
  Annotation/Mail and Angus Mail under EPL-2.0; per-file EDL terms remain intact.
- Alpine: exact package name/version, license expression and source commit are
  recorded in `alpine-packages.txt`. The source bundle contains the original
  licenses with each package's full source and distribution build recipe.
- CPython: `/usr/local/lib/python3.13/LICENSE.txt`.
- Agent Python dependencies: `/opt/dependencies/<distribution>.dist-info/` license
  files; installed versions are in `python-packages.txt` beside this file.
- Holmes Python dependencies retain their installed `.dist-info` license metadata. The release manifest records the runtime versions, with exact upstream source archives or the original pure-Python universal wheel when no source archive exists for the recorded permissively licensed package.
- The Holmes image also includes the upstream Apache-2.0 license at `/usr/share/causelume/licenses/HOLMESGPT-LICENSE`.

Reproduce the bundle after building the final Linux images, using Python 3.13
and Docker (network access to the official distributions is required). Use the
full commit tag from the Release for both the save and collector commands, so
the archive RepoTags select the intended image:

```sh
docker save <APP_IMAGE> -o app.tar
docker save <AGENT_IMAGE> -o agent.tar
docker save <HOLMES_IMAGE> -o holmes.tar
python scripts/release/collect_image_sources.py --app <APP_IMAGE> --agent <AGENT_IMAGE> \
  --holmes <HOLMES_IMAGE> --app-archive app.tar --agent-archive agent.tar --holmes-archive holmes.tar --version <VERSION> --output <LOCAL_OUTPUT_DIRECTORY>
```

Use a dedicated output directory. The collector retains only `manifest.json` there and the versioned ZIP beside the directory. Each invocation stages downloads and extracted files in a fresh `collect-*` subdirectory and releases it on success or exception. After a hard kill, confirm no collector uses the interrupted directory before retiring it. Keep the original image archives until promotion has been verified.

Source collection must complete before publishing the images. The current Holmes image removes the unused `argocd`, `helm`, and `kubectl` executables before copying its runtime filesystem into the final image. The release workflow verifies these CLIs are absent. A missing exact version or checksum mismatch is a release failure. Do not publish a partial bundle.

The candidate scan receipt records exact image identity, report hashes and aggregate clean findings from the three container-image archive scans. The release workflow separately encrypts original reports for recipient review, including the base images, intermediate targets and acceptance services. Verify keeps raw reports on its runner and exports a separate two-image verification-only receipt after successful source scans. Neither receipt alone is legal, business or release acceptance.
This source collection does not make the Causelume application subject to the
licenses of independently distributed operating-system tools or runtimes.
