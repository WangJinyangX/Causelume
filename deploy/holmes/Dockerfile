FROM robustadev/holmes:0.49.0@sha256:e17b24d30afb70d1808fd1c03a6c2520b6e91d3cabde25e88872ccedada5f7e2 AS holmes-runtime

RUN apk add --no-cache --upgrade busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35 \
    libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 sqlite-libs=3.54.1-r1 \
    krb5-libs=1.22.5-r0

RUN --mount=type=bind,source=deploy/holmes/requirements.lock,target=/tmp/requirements.lock,ro \
    wget -q -O /tmp/causelume-build-pip.whl https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl && \
    echo '5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb  /tmp/causelume-build-pip.whl' | sha256sum -c - && \
    PYTHONPATH=/tmp/causelume-build-pip.whl /venv/bin/python -m pip --disable-pip-version-check \
        install --no-cache-dir --only-binary=:all: --require-hashes --no-deps --index-url https://pypi.org/simple -r /tmp/requirements.lock && \
    PYTHONPATH=/tmp/causelume-build-pip.whl /venv/bin/python -m pip --disable-pip-version-check check && \
    rm /tmp/causelume-build-pip.whl

COPY deploy/holmes/read_frozen.py /opt/causelume/read_frozen.py
COPY deploy/holmes/HOLMESGPT-LICENSE /usr/share/causelume/licenses/HOLMESGPT-LICENSE
COPY LICENSE THIRD_PARTY_NOTICES.md deploy/licenses/SOURCES.md /usr/share/causelume/licenses/

# The Causelume toolset never invokes these CLIs. Copy the resulting filesystem
# into a new image so their executables are also absent from distributed layers.
RUN rm /usr/local/bin/argocd /usr/local/bin/helm /usr/local/bin/kubectl

FROM scratch
COPY --from=holmes-runtime / /
ENV PATH="/venv/bin:/usr/local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    LANG=C.UTF-8 PYTHONUNBUFFERED=1 PYTHONPATH=".:/app/holmes" \
    PYTHON_VERSION=3.11.18 PYTHON_SHA256=9120e0a653868f6e3698d36cdd99e5a58903ec9469e448f21d98f7b16d8fa290
LABEL org.opencontainers.image.source="https://github.com/WangJinyangX/Causelume" \
      org.opencontainers.image.base.name="docker.io/robustadev/holmes:0.49.0" \
      org.opencontainers.image.base.digest="sha256:e17b24d30afb70d1808fd1c03a6c2520b6e91d3cabde25e88872ccedada5f7e2"
WORKDIR /app
ENTRYPOINT ["python", "holmes_cli.py"]
