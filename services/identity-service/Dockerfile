# Integration image. Docker Desktop already has this tag; build with --pull=false.
FROM python:3.12-slim
WORKDIR /opt/identity
COPY pyproject.toml ./
COPY app/ app/
# The USER performs this build later. pip needs Internet/PyPI at build time.
# pyproject.toml is the single dependency source, including the pinned JWT stack.
RUN --mount=type=secret,id=corporate_ca,target=/run/secrets/corporate_ca \
    --mount=type=tmpfs,target=/run/build-tls \
    python -c 'import sys; assert sys.version_info[:2] == (3, 12)' \
    && cat /etc/ssl/certs/ca-certificates.crt > /run/build-tls/ca-bundle.pem \
    && if [ -f /run/secrets/corporate_ca ]; then \
         printf '\n' >> /run/build-tls/ca-bundle.pem; \
         cat /run/secrets/corporate_ca >> /run/build-tls/ca-bundle.pem; \
         python -c 'import ssl; ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cafile="/run/secrets/corporate_ca")'; \
       fi \
    && export PIP_CERT=/run/build-tls/ca-bundle.pem \
              REQUESTS_CA_BUNDLE=/run/build-tls/ca-bundle.pem \
              SSL_CERT_FILE=/run/build-tls/ca-bundle.pem \
    && python -c 'import ssl; ssl.create_default_context(cafile="/run/build-tls/ca-bundle.pem")' \
    && python -m pip install --no-cache-dir '.[dev]' \
    && python -m pip check \
    && python -m pip freeze --all > /opt/identity/dependencies.txt
COPY migrations/ migrations/
COPY alembic.ini ./
COPY integration/*.py integration/
RUN chmod -R a-w /opt/identity
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
USER 10001:10001
CMD ["python", "-m", "integration.compose_runtime", "serve"]
