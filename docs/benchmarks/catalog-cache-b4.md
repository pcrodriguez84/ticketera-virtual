# Benchmark del catálogo público — Bloque B

Generado: 2026-12-11T02:54:26.212914+00:00

## Configuración

- Dataset: **3000** eventos publicados.
- Paginación: **150** páginas de **20** elementos.
- Solicitudes medidas por corrida: **150**.
- Concurrencia: **8**.
- Repeticiones por modo: **3**.
- TTL: **30** s.
- Frío: namespace `catalog:v1:*` vaciado antes de medir; cada página se solicita una vez, sin calentamiento de esas páginas.
- Caliente: las mismas páginas se precargan antes de medir; las solicitudes medidas son HIT.
- Deshabilitado: `CATALOG_CACHE_ENABLED=false`; toda lectura va al origen.
- Calentamiento de conexiones HTTP y precarga quedan fuera de la medición.

## Entorno

- Plataforma: Linux-6.8.0-155-generic-x86_64-with-glibc2.36
- CPU: 2 · RAM: 5.79 GiB · Python: 3.12.16
- PostgreSQL: 16.2 · Redis: 6.2.14 · HTTPX: 0.29.0
- Base: `postgresql+psycopg://postgres@127.0.0.1:55439/event_benchmark`

## Resultados por corrida

| Modo | Rep | Solicitudes | Promedio ms | p50 ms | p95 ms | req/s | Error % | HIT | MISS | Hit ratio | Origen |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Deshabilitada | 1 | 150 | 167.17 | 147.32 | 295.72 | 47.27 | 0.00% | 0 | 0 | N/A | 150 |
| Deshabilitada | 2 | 150 | 117.84 | 116.00 | 162.29 | 66.78 | 0.00% | 0 | 0 | N/A | 150 |
| Deshabilitada | 3 | 150 | 118.82 | 115.50 | 175.45 | 66.39 | 0.00% | 0 | 0 | N/A | 150 |
| Fría | 1 | 150 | 165.67 | 144.86 | 310.11 | 47.74 | 0.00% | 0 | 150 | 0.00% | 150 |
| Fría | 2 | 150 | 125.20 | 122.46 | 176.15 | 62.91 | 0.00% | 0 | 150 | 0.00% | 150 |
| Fría | 3 | 150 | 155.20 | 141.63 | 266.90 | 50.58 | 0.00% | 0 | 150 | 0.00% | 150 |
| Caliente | 1 | 150 | 34.28 | 32.36 | 49.17 | 228.51 | 0.00% | 150 | 0 | 100.00% | 0 |
| Caliente | 2 | 150 | 48.40 | 47.02 | 70.73 | 162.39 | 0.00% | 150 | 0 | 100.00% | 0 |
| Caliente | 3 | 150 | 34.68 | 33.20 | 47.01 | 227.02 | 0.00% | 150 | 0 | 100.00% | 0 |

## Resumen por modo

| Modo | Repeticiones | Solicitudes | Promedio ms | p50 ms | p95 ms | p95 mediana de corridas ms | req/s mediana | Error % | HIT | MISS | Hit ratio | Origen |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Deshabilitada | 3 | 450 | 134.61 | 120.14 | 260.19 | 175.45 | 66.39 | 0.00% | 0 | 0 | N/A | 450 |
| Fría | 3 | 450 | 148.69 | 133.23 | 250.51 | 266.90 | 50.58 | 0.00% | 0 | 450 | 0.00% | 450 |
| Caliente | 3 | 450 | 39.12 | 35.88 | 65.17 | 49.17 | 227.02 | 0.00% | 450 | 0 | 100.00% | 0 |

## Comparación

- Mejora de p95 caliente frente a deshabilitada: **71.98 %** (mediana de p95 por corrida).
- Mejora de p95 fría frente a deshabilitada: **-52.12 %**.
- Objetivo experimental del 20 %: **alcanzado**.

El 20 % es una hipótesis de la planificación, no un criterio para alterar datos ni para declarar inválido el experimento.

## Reproducción

```sh
cd services/event-service
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
export BENCHMARK_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@127.0.0.1:PORT/DB'
PATH="$PWD/.venv/bin:$PATH" python scripts/benchmark_catalog.py \
  --database-url "$BENCHMARK_DATABASE_URL" --reset \
  --events 3000 \
  --page-size 20 \
  --concurrency 8 \
  --repetitions 3
```

El script inicia Redis y la API en puertos loopback efímeros, aplica migraciones y reinicia la API por modo. `--reset` vacía únicamente el dataset de Event en la base indicada; debe apuntar a una base descartable. Los datos crudos por solicitud están en el JSON hermano.
