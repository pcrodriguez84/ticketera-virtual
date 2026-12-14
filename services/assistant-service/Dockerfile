FROM python:3.12-slim
WORKDIR /srv/assistant
ENV ASSISTANT_MODEL_CACHE_DIR=/opt/assistant-model
COPY pyproject.toml alembic.ini ./
COPY app ./app
COPY migrations ./migrations
COPY scripts/preload_model.py ./scripts/preload_model.py
RUN pip install --no-cache-dir torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir . \
    && python scripts/preload_model.py --cache-dir "$ASSISTANT_MODEL_CACHE_DIR" \
    && chmod -R a+rX "$ASSISTANT_MODEL_CACHE_DIR"
ENV HF_HUB_OFFLINE=1
USER 65534:65534
# Fallar durante la preparación si el snapshot no es utilizable por el runtime.
RUN --network=none python -c "import os; from app.adapters.embeddings import SentenceEncoder; assert len(SentenceEncoder(os.environ['ASSISTANT_MODEL_CACHE_DIR']).encode('música')) == 384"
EXPOSE 8004
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
    CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8004/health', timeout=3).close()"
CMD ["uvicorn", "app.bootstrap:create_app", "--factory", "--host", "0.0.0.0", "--port", "8004"]
