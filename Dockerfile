FROM ubuntu:24.04 AS compiler
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates clang curl git libc6-dev
RUN curl -fsSL https://raw.githubusercontent.com/anomalyco/blood/v0.0.29/tools/install/install.sh -o /tmp/install.sh \
    && sh /tmp/install.sh --version 0.0.29
ENV PATH="/root/.blood/bin:${PATH}"
WORKDIR /src
COPY workspace.blood package.blood package.lock ./
COPY gui/client/ gui/client/
COPY src/ src/
RUN blood pkg fetch && blood build --release transfuse.main -o /usr/local/bin/transfuse

FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/* \
    && mkdir /data && chown ubuntu:ubuntu /data
COPY --from=compiler /usr/local/bin/transfuse /usr/local/bin/transfuse
COPY licenses/ /usr/share/doc/transfuse/licenses/
USER ubuntu
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s CMD curl -fsS http://127.0.0.1:8787/healthz || exit 1
ENTRYPOINT ["transfuse"]
CMD ["serve"]
