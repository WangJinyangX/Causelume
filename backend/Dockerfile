FROM maven:3.9-eclipse-temurin-21@sha256:99e61abcff91a9b1333463bd8451fb18495d6eba9250ac66a338b518f8278320 AS build
WORKDIR /src
COPY backend/pom.xml backend/pom.xml
COPY frontend/public frontend/public
COPY backend/src/main backend/src/main
RUN --mount=type=cache,target=/root/.m2 mvn -q -f backend/pom.xml -Dmaven.test.skip=true package dependency:list -DincludeScope=runtime -DoutputFile=/src/runtime-dependencies.txt

FROM eclipse-temurin:21-jre-alpine-3.24@sha256:5d7689f47d670aca766b9503a70bccc2d73b4eb9221ae8f714ae958313c4ce70
# Keep fixes from Alpine 3.24 that postdate the pinned base image.
RUN apk add --no-cache --upgrade busybox=1.37.0-r34 busybox-binsh=1.37.0-r34 ssl_client=1.37.0-r34 \
    zlib=1.4-r0 openssl=3.5.10-r0 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 sqlite-libs=3.54.1-r1 \
    gnutls=3.8.14-r0 libfontenc=1.1.10-r0 libexpat=2.11.0-r0
WORKDIR /app
# Preserve the numeric identity that owns existing H2 volumes.
RUN mkdir /app/data && chown 999:999 /app/data
COPY --from=build /src/backend/target/causelume-1.4.0.jar /app/server.jar
COPY LICENSE THIRD_PARTY_NOTICES.md deploy/licenses/SOURCES.md /usr/share/causelume/licenses/
COPY --from=build /src/runtime-dependencies.txt /usr/share/causelume/licenses/java-dependencies.txt
RUN cp /lib/apk/db/installed /usr/share/causelume/licenses/alpine-packages.txt
LABEL org.opencontainers.image.source="https://github.com/WangJinyangX/Causelume"
USER 999:999
EXPOSE 8080
ENTRYPOINT ["java","-jar","/app/server.jar"]
