FROM python:3.12-bookworm

# Herramientas básicas de desarrollo
RUN apt-get update && apt-get install -y \
    git \
    curl \
    ca-certificates \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Node.js y npm (necesarios para OpenCode y OpenSpec)
RUN curl -fsSL https://deb.nodesource.com/setup_24.x | bash - \
    && apt-get install -y nodejs

# Herramientas de desarrollo guiado por especificaciones e IA
RUN npm install -g @fission-ai/openspec@2.0.0 opencode-ai@1.19.5

# Docker CLI y Compose plugin oficiales, sin Docker Engine
RUN install -m 0755 -d /etc/apt/keyrings \
    && curl -fsSL https://download.docker.com/linux/debian/gpg \
        -o /etc/apt/keyrings/docker.asc \
    && chmod a+r /etc/apt/keyrings/docker.asc \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian bookworm stable" \
        > /etc/apt/sources.list.d/docker.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        docker-ce-cli \
        docker-compose-plugin \
        gosu \
        socat \
    && rm -rf /var/lib/apt/lists/*

# Usuario de desarrollo sin privilegios de administrador
RUN useradd -m -s /bin/bash -u 1000 vscode \
    && (getent group docker >/dev/null || groupadd --system docker) \
    && usermod -aG docker vscode

COPY .devcontainer/docker-init.sh /usr/local/share/docker-init.sh
RUN chmod 755 /usr/local/share/docker-init.sh

USER vscode

WORKDIR /workspace
