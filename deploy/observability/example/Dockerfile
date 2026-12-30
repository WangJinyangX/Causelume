FROM maven:3.10.3-eclipse-temurin-21-alpine@sha256:b89cbcae2f19f63762f2d10964c2e3d87000ad8532ff04c4cebc19ef0d115f2e AS build-base
RUN apk add --no-cache --upgrade busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35 \
    zlib=1.4-r0 openssl=3.5.10-r0 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 sqlite-libs=3.54.1-r1 libexpat=2.11.0-r0

FROM build-base AS build
WORKDIR /src
COPY pom.xml .
COPY src src
# Keep the POM-specific repository in the build stage, outside the shared cache.
RUN --mount=type=cache,id=causelume-example-maven-3.10.3,target=/maven-cache,sharing=locked \
    repo="/maven-cache/$(sha256sum pom.xml | cut -d' ' -f1)" && \
    mvn -B -ntp -itr -C -Dmaven.artifact.threads=2 -Dmaven.repo.local="$repo" package && \
    cp -a "$repo" /src/maven-repository

FROM eclipse-temurin:21-jre-alpine-3.24@sha256:5d7689f47d670aca766b9503a70bccc2d73b4eb9221ae8f714ae958313c4ce70 AS runtime-base
# Keep fixes from Alpine 3.24 that postdate the pinned base image.
RUN apk add --no-cache --upgrade busybox=1.37.0-r35 busybox-binsh=1.37.0-r35 ssl_client=1.37.0-r35 \
    zlib=1.4-r0 openssl=3.5.10-r0 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 sqlite-libs=3.54.1-r1 \
    gnutls=3.8.14-r0 libfontenc=1.1.10-r0 libexpat=2.11.0-r0

FROM runtime-base
WORKDIR /app
RUN mkdir -p /var/log/causelume && chown 65532:65532 /var/log/causelume
COPY --from=build /src/target/observation-example-1.0.jar /app/example.jar
USER 65532:65532
ENTRYPOINT ["java", "-jar", "/app/example.jar"]
