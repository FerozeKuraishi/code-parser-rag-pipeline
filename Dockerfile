# syntax=docker/dockerfile:1.7
# Bootstrap happens only at build time: every download is pinned and checksum-verified.
# The runtime image needs only Postgres, the configured Ollama endpoint and public Git remotes.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

FROM ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
# Dependencies first so source edits do not invalidate the dependency layer.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

# gitleaks scanner, same pinned release and checksum as scripts/bootstrap-wsl.sh.
ARG GITLEAKS_VERSION=8.30.1
ADD --checksum=sha256:551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb \
    https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz \
    /tmp/gitleaks.tar.gz
RUN tar -xzf /tmp/gitleaks.tar.gz -C /usr/local/bin gitleaks && /usr/local/bin/gitleaks version

# Token-count encoding, stored under tiktoken's cache name; kb.tokens re-verifies the hash.
ADD --chmod=0644 \
    --checksum=sha256:223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7 \
    https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken \
    /opt/token-cache/9b5ad71b2ce5302211f9c61530b329a4922fc6a4

FROM ${PYTHON_IMAGE} AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home kb \
    && install -d -o kb -g kb /data \
    && git config --system --add safe.directory /sources/kb-local \
    && git config --system --add safe.directory /sources/kb-local/.git \
    && git config --system --add safe.directory /sources/kb-context \
    && git config --system --add safe.directory /sources/kb-context/.git
COPY --from=build /opt/venv /opt/venv
COPY --from=build /usr/local/bin/gitleaks /usr/local/bin/gitleaks
COPY --from=build /opt/token-cache /opt/token-cache
WORKDIR /app
# kb resolves migrations, scanner rules, corpus policy and golden questions from here.
COPY sql ./sql
COPY config/kb.yaml config/gitleaks.toml ./config/
COPY corpus/repos.yaml ./corpus/
COPY eval ./eval
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    TIKTOKEN_CACHE_DIR=/opt/token-cache \
    KB_GITLEAKS_PATH=/usr/local/bin/gitleaks \
    KB_DATA_ROOT=/data
USER kb
RUN kb version && python -c "from kb.tokens import token_count; assert token_count('ok') > 0"
ENTRYPOINT ["kb"]
CMD ["--help"]
