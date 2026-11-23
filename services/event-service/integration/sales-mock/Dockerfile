FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN pip install --no-cache-dir PyJWT cryptography httpx
COPY integration/sales-mock/server.py /app/server.py
EXPOSE 8080
CMD ["python", "/app/server.py"]
