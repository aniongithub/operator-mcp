FROM python:3.12.8-slim-bookworm@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0

ARG DEBIAN_FRONTEND=noninteractive
ARG USERNAME=vscode

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        adb \
        bash \
        ca-certificates \
        git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash "${USERNAME}"

COPY requirements-dev.txt /tmp/operator-requirements-dev.txt
RUN python -m pip install --no-cache-dir --require-hashes -r /tmp/operator-requirements-dev.txt

ENV LANG=C.UTF-8
ENV LC_ALL=C.UTF-8
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
ENV PYTHONPATH=/workspaces/operator/src

WORKDIR /workspaces/operator
