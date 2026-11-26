# Intentionally unbuildable until images.json and requirements.lock are verified.
# BASE_IMAGE must be an approved python:3.12.<patch>-slim-bookworm@sha256 digest.
ARG BASE_IMAGE
FROM ${BASE_IMAGE} AS runtime
WORKDIR /opt/identity
COPY integration/docker/requirements.lock /opt/requirements.lock
COPY integration/docker/images.json /opt/images.json
RUN python -c "import json,sys; sys.exit(0 if json.load(open('/opt/images.json'))['status'] == 'verified' else 'BLOCKED: unverified image and wheel artifacts')"
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /opt/requirements.lock
COPY app/ ./app/
COPY migrations/ ./migrations/
COPY alembic.ini ./alembic.ini
COPY integration/ ./integration/
RUN chmod -R a-w /opt/identity && mkdir -p /run/identity-home && chown 10001:10001 /run/identity-home && chmod 700 /run/identity-home
ENV HOME=/run/identity-home PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
USER 10001:10001
ENTRYPOINT ["python", "-m", "integration.runner"]
