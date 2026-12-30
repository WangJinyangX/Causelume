FROM restic/restic:0.20.0@sha256:93999df80d4ac6cb148e82d2ef1fe6a81996f17ff535e772723538211b31555a AS restic
FROM postgres:18.7-bookworm@sha256:d010eedf02d9fddccef1645e12d6ea4154b2b412606e130bc2149740613fcbc0 AS backup-tools
COPY --from=restic /usr/bin/restic /usr/local/bin/restic
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*

FROM backup-tools
COPY backup.sh /usr/local/bin/backup
COPY restore.sh /usr/local/bin/restore-check
COPY recovery-status.sh /usr/local/lib/causelume/recovery-status.sh
RUN chmod 755 /usr/local/bin/backup /usr/local/bin/restore-check
ENTRYPOINT ["/usr/local/bin/backup"]
