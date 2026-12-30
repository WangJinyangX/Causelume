FROM python:3.13.18-alpine3.24@sha256:8bcfa47b04b853a17aaf909362b847b2112fd6ec4105ea553ef9a43bafbb5916 AS python
RUN apk add --no-cache --upgrade busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35 \
    zlib=1.4-r0 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 sqlite-libs=3.54.1-r1

FROM python AS dependencies
COPY agent/requirements.txt /tmp/requirements.txt
RUN python -m pip --disable-pip-version-check install --no-cache-dir --no-deps --require-hashes \
    'https://files.pythonhosted.org/packages/81/58/267b69da183283de67d6f1567dca30b7725f556a5a96451a096e426097e4/pip-26.3.1-py3-none-any.whl#sha256=5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb' && \
    python -m pip --disable-pip-version-check install --no-cache-dir --require-hashes --only-binary=:all: --target /opt/dependencies -r /tmp/requirements.txt

FROM python AS stdlib
# Dependencies are installed during the build, so the runtime can omit pip.
RUN python -m pip uninstall --yes pip && rm -r /usr/local/lib/python3.13/ensurepip

FROM stdlib AS runtime
ENV PYTHONPATH=/opt/dependencies PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 BIND_HOST=0.0.0.0
WORKDIR /app
COPY --from=dependencies /opt/dependencies /opt/dependencies
COPY agent/common.py agent/observability.py agent/skywalking.py agent/investigator.py agent/checkout_evidence.py agent/checkout.py ./
COPY LICENSE THIRD_PARTY_NOTICES.md deploy/licenses/SOURCES.md /usr/share/causelume/licenses/
RUN cp /lib/apk/db/installed /usr/share/causelume/licenses/alpine-packages.txt \
 && python -c "import importlib.metadata as m; print('\n'.join(sorted(d.metadata['Name']+'=='+d.version for d in m.distributions(path=['/opt/dependencies']))))" > /usr/share/causelume/licenses/python-packages.txt
LABEL org.opencontainers.image.source="https://github.com/WangJinyangX/Causelume"
USER 65532:65532
CMD ["python", "investigator.py"]
