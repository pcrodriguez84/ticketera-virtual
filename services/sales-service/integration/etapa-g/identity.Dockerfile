FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1

WORKDIR /opt/identity

COPY pyproject.toml ./
COPY app ./app
RUN pip install --upgrade pip \
    && pip install '.[dev]' \
    && pip check

COPY migrations ./migrations
COPY alembic.ini ./
COPY integration/*.py ./integration/
RUN chmod -R a-w /opt/identity

USER 10001:10001

CMD ["python", "-m", "integration.compose_runtime", "serve"]
