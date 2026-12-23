FROM restic/restic:0.19.1@sha256:136600b6ff6843d61d355f7f71f460a166429f35de6fd11b568fece3c9a4d510 AS restic
FROM postgres:18.7-bookworm@sha256:e742a2668255221388004f3a42b6150a2103f5054ab3a4a93ae9e4f01e551c35
COPY --from=restic /usr/bin/restic /usr/local/bin/restic
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY backup.sh /usr/local/bin/backup
COPY restore.sh /usr/local/bin/restore-check
COPY recovery-status.sh /usr/local/lib/causelume/recovery-status.sh
RUN chmod 755 /usr/local/bin/backup /usr/local/bin/restore-check
ENTRYPOINT ["/usr/local/bin/backup"]
