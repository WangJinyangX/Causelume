FROM maven:3.9-eclipse-temurin-21@sha256:99e61abcff91a9b1333463bd8451fb18495d6eba9250ac66a338b518f8278320 AS build
WORKDIR /src
COPY pom.xml .
COPY src src
RUN --mount=type=cache,target=/root/.m2 mvn -q package

FROM eclipse-temurin:21-jre-alpine-3.24@sha256:5d7689f47d670aca766b9503a70bccc2d73b4eb9221ae8f714ae958313c4ce70
# Keep fixes from Alpine 3.24 that postdate the pinned base image.
RUN apk add --no-cache --upgrade busybox=1.37.0-r34 busybox-binsh=1.37.0-r34 ssl_client=1.37.0-r34 \
    zlib=1.4-r0 openssl=3.5.10-r0 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 \
    gnutls=3.8.14-r0 libfontenc=1.1.10-r0 libexpat=2.11.0-r0
WORKDIR /app
RUN mkdir -p /var/log/causelume && chown 65532:65532 /var/log/causelume
COPY --from=build /src/target/observation-example-1.0.jar /app/example.jar
USER 65532:65532
ENTRYPOINT ["java", "-jar", "/app/example.jar"]
