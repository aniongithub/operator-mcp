FROM ghcr.io/astral-sh/uv:0.7.12 AS uv

FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        git \
        libnss-mdns \
        python3 \
        python3-venv \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /uvx /usr/local/bin/

ARG USERNAME=vscode
RUN if id -u "${USERNAME}" >/dev/null 2>&1; then \
        usermod --shell /bin/bash "${USERNAME}"; \
    elif id -u ubuntu >/dev/null 2>&1; then \
        usermod \
            --login "${USERNAME}" \
            --home "/home/${USERNAME}" \
            --move-home \
            --shell /bin/bash \
            ubuntu; \
    else \
        useradd --create-home --shell /bin/bash "${USERNAME}"; \
    fi

ENV LANG=C.UTF-8
ENV LC_ALL=C.UTF-8

WORKDIR /workspaces/operator
