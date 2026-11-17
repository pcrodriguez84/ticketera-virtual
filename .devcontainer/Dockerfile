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

# Usuario de desarrollo sin privilegios de administrador
RUN useradd -m -s /bin/bash -u 1000 vscode

USER vscode

WORKDIR /workspace
