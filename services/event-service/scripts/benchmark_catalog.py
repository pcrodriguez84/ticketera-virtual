#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import mean, median
from uuid import uuid4

import httpx
from redis import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

SERVICE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_ROOT.parents[1]
MODES = ("disabled", "cold", "hot")
MODE_ORDERS = (
    ("disabled", "cold", "hot"),
    ("hot", "cold", "disabled"),
    ("cold", "disabled", "hot"),
)
CACHE_FIELDS = ("hits", "misses", "bypass", "errors", "invalidations", "origin_reads")


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile requires samples")
    position = (len(ordered) - 1) * fraction
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def redis_version(client: Redis) -> str:
    info = client.info("server")
    return str(info.get("redis_version", "unknown"))


def start_redis(binary: str, directory: Path) -> tuple[subprocess.Popen, Redis, int]:
    port = free_port()
    process = subprocess.Popen(
        [
            binary,
            "--port",
            str(port),
            "--bind",
            "127.0.0.1",
            "--save",
            "",
            "--appendonly",
            "no",
            "--dir",
            str(directory),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    client = Redis(host="127.0.0.1", port=port, socket_timeout=1)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Isolated Redis exited during startup")
        try:
            if client.ping():
                return process, client, port
        except Exception:
            time.sleep(0.05)
    process.kill()
    process.wait()
    raise RuntimeError("Timed out waiting for isolated Redis")


def stop_process(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def clear_catalog_namespace(client: Redis) -> int:
    deleted = 0
    batch: list[bytes] = []
    for key in client.scan_iter(match="catalog:v1:*", count=500):
        batch.append(key)
        if len(batch) >= 500:
            deleted += int(client.delete(*batch))
            batch.clear()
    if batch:
        deleted += int(client.delete(*batch))
    return deleted


def migrate(database_url: str) -> None:
    env = os.environ.copy()
    env["EVENT_SERVICE_DATABASE_URL"] = database_url
    env["EVENT_SERVICE_DB_SCHEMA"] = "events"
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=SERVICE_ROOT,
        env=env,
        check=True,
    )


def seed_events(database_url: str, count: int) -> int:
    engine = create_engine(database_url)
    now = datetime.now(UTC)
    rows = []
    for index in range(count):
        starts_at = now + timedelta(minutes=index)
        created_at = now + timedelta(seconds=index)
        rows.append(
            {
                "id": str(uuid4()),
                "owner_id": str(uuid4()),
                "title": f"Benchmark event {index:05d}",
                "starts_at": starts_at,
                "ends_at": starts_at + timedelta(hours=2),
                "venue": json.dumps({"name": "Benchmark venue", "city": "La Plata"}),
                "created_at": created_at,
                "published_at": created_at,
            }
        )
    statement = text(
        """
        INSERT INTO events.events (
            id, owner_id, title, description, starts_at, ends_at, venue,
            status, version, created_at, updated_at, published_at
        ) VALUES (
            CAST(:id AS uuid), CAST(:owner_id AS uuid), :title, NULL,
            :starts_at, :ends_at, CAST(:venue AS jsonb), 'PUBLISHED', 1,
            :created_at, :created_at, :published_at
        )
        """
    )
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE events.outbox_messages CASCADE"))
        conn.execute(text("TRUNCATE TABLE events.events RESTART IDENTITY CASCADE"))
        conn.execute(statement, rows)
    engine.dispose()
    return count


def start_api(
    database_url: str,
    redis_port: int,
    cache_enabled: bool,
    ttl_seconds: int,
    log_path: Path,
) -> tuple[subprocess.Popen, object, int]:
    port = free_port()
    env = os.environ.copy()
    env.update(
        {
            "EVENT_SERVICE_ENVIRONMENT": "test",
            "EVENT_SERVICE_DATABASE_URL": database_url,
            "EVENT_SERVICE_DB_SCHEMA": "events",
            "EVENT_SERVICE_LOG_LEVEL": "INFO",
            "CATALOG_CACHE_ENABLED": "true" if cache_enabled else "false",
            "CATALOG_CACHE_HOST": "127.0.0.1",
            "CATALOG_CACHE_PORT": str(redis_port),
            "CATALOG_CACHE_TTL_SECONDS": str(ttl_seconds),
            "CATALOG_CACHE_TIMEOUT_MS": "100",
        }
    )
    log_file = log_path.open("w")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=SERVICE_ROOT,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log_file.close()
            raise RuntimeError(f"API exited during startup; see {log_path}")
        try:
            response = httpx.get(
                f"{url}/v1/events", params={"page": 1, "pageSize": 1}, timeout=2
            )
            if response.status_code == 200:
                return process, log_file, port
        except httpx.HTTPError:
            pass
        time.sleep(0.05)
    stop_process(process)
    log_file.close()
    raise RuntimeError(f"Timed out waiting for API; see {log_path}")


def fetch_page(
    client: httpx.Client,
    base_url: str,
    page: int,
    page_size: int,
    correlation_id: str,
) -> dict:
    started = time.perf_counter()
    try:
        response = client.get(
            f"{base_url}/v1/events",
            params={"page": page, "pageSize": page_size},
            headers={"X-Correlation-ID": correlation_id},
        )
        latency_ms = (time.perf_counter() - started) * 1000
        return {
            "page": page,
            "status": response.status_code,
            "latency_ms": latency_ms,
            "error": None,
        }
    except Exception as exc:
        latency_ms = (time.perf_counter() - started) * 1000
        return {
            "page": page,
            "status": None,
            "latency_ms": latency_ms,
            "error": type(exc).__name__,
        }


def execute_pages(
    client: httpx.Client,
    base_url: str,
    pages: list[int],
    page_size: int,
    concurrency: int,
    prefix: str,
) -> tuple[list[dict], float]:
    correlation_ids = [f"{prefix}-{index}" for index in range(len(pages))]
    started = time.perf_counter()
    samples: list[dict] = []
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = [
            executor.submit(
                fetch_page, client, base_url, page, page_size, correlation_id
            )
            for page, correlation_id in zip(pages, correlation_ids, strict=True)
        ]
        for future in as_completed(futures):
            samples.append(future.result())
    wall_seconds = time.perf_counter() - started
    samples.sort(key=lambda item: item["page"])
    return samples, wall_seconds


def collect_cache_metrics(
    log_path: Path, correlation_ids: set[str], timeout: float = 5
) -> dict[str, dict]:
    deadline = time.monotonic() + timeout
    found: dict[str, dict] = {}
    while time.monotonic() < deadline:
        found.clear()
        with log_path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if payload.get("message") != "http_request":
                    continue
                correlation_id = payload.get("correlationId")
                if correlation_id in correlation_ids:
                    found[correlation_id] = payload.get("catalog", {})
        if len(found) == len(correlation_ids):
            break
        time.sleep(0.1)
    missing = correlation_ids - found.keys()
    if missing:
        raise RuntimeError(f"Missing correlation logs for {len(missing)} requests")
    return found


def summarize_run(
    mode: str,
    repetition: int,
    samples: list[dict],
    wall_seconds: float,
    cache: dict[str, dict],
    concurrency: int,
) -> dict:
    latencies = [sample["latency_ms"] for sample in samples]
    errors = sum(
        sample["error"] is not None
        or sample["status"] is None
        or sample["status"] != 200
        for sample in samples
    )
    totals = {
        field: sum(int(entry.get(field, 0)) for entry in cache.values())
        for field in CACHE_FIELDS
    }
    hit_denominator = totals["hits"] + totals["misses"]
    return {
        "mode": mode,
        "repetition": repetition,
        "concurrency": concurrency,
        "requests": len(samples),
        "wall_seconds": wall_seconds,
        "throughput_rps": len(samples) / wall_seconds if wall_seconds else 0.0,
        "avg_latency_ms": mean(latencies),
        "p50_latency_ms": percentile(latencies, 0.50),
        "p95_latency_ms": percentile(latencies, 0.95),
        "http_errors": errors,
        "error_rate": errors / len(samples) if samples else 0.0,
        "hits": totals["hits"],
        "misses": totals["misses"],
        "bypass": totals["bypass"],
        "cache_errors": totals["errors"],
        "invalidations": totals["invalidations"],
        "origin_reads": totals["origin_reads"],
        "hit_ratio": totals["hits"] / hit_denominator if hit_denominator else None,
        "samples": samples,
    }


def aggregate_runs(runs: list[dict]) -> dict:
    samples = [sample for run in runs for sample in run["samples"]]
    latencies = [sample["latency_ms"] for sample in samples]
    requests = len(samples)
    hits = sum(run["hits"] for run in runs)
    misses = sum(run["misses"] for run in runs)
    hit_denominator = hits + misses
    errors = sum(run["http_errors"] for run in runs)
    return {
        "repetitions": len(runs),
        "requests": requests,
        "avg_latency_ms": mean(latencies),
        "p50_latency_ms": percentile(latencies, 0.50),
        "p95_latency_ms": percentile(latencies, 0.95),
        "p95_median_run_ms": median(run["p95_latency_ms"] for run in runs),
        "throughput_rps_median": median(run["throughput_rps"] for run in runs),
        "http_errors": errors,
        "error_rate": errors / requests if requests else 0.0,
        "hits": hits,
        "misses": misses,
        "bypass": sum(run["bypass"] for run in runs),
        "cache_errors": sum(run["cache_errors"] for run in runs),
        "invalidations": sum(run["invalidations"] for run in runs),
        "origin_reads": sum(run["origin_reads"] for run in runs),
        "hit_ratio": hits / hit_denominator if hit_denominator else None,
    }


def environment_details(database_url: str, redis: Redis) -> dict:
    engine = create_engine(database_url)
    with engine.connect() as conn:
        postgres_version = conn.scalar(text("SHOW server_version"))
        database = conn.scalar(text("SELECT current_database()"))
    engine.dispose()
    try:
        memory_kib = int(
            next(
                line.split()[1]
                for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemTotal:")
            )
        )
        memory_gib = round(memory_kib / 1024 / 1024, 2)
    except Exception:
        memory_gib = None
    try:
        git_revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True
        ).strip()
        git_dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=REPO_ROOT, text=True
            ).strip()
        )
    except Exception:
        git_revision = None
        git_dirty = None
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or None,
        "cpu_count": os.cpu_count(),
        "memory_gib": memory_gib,
        "python": platform.python_version(),
        "httpx": httpx.__version__,
        "postgresql_server": postgres_version,
        "database": database,
        "database_url": make_url(database_url).render_as_string(hide_password=True),
        "redis_server": redis_version(redis),
        "git_revision": git_revision,
        "git_dirty": git_dirty,
    }


def render_markdown(result: dict) -> str:
    lines = [
        "# Benchmark del catálogo público — Bloque B",
        "",
        f"Generado: {result['environment']['generated_at']}",
        "",
        "## Configuración",
        "",
        f"- Dataset: **{result['configuration']['events']}** eventos publicados.",
        f"- Paginación: **{result['configuration']['pages']}** páginas de "
        f"**{result['configuration']['page_size']}** elementos.",
        f"- Solicitudes medidas por corrida: **{result['configuration']['pages']}**.",
        f"- Concurrencia: **{result['configuration']['concurrency']}**.",
        f"- Repeticiones por modo: **{result['configuration']['repetitions']}**.",
        f"- TTL: **{result['configuration']['ttl_seconds']}** s.",
        "- Frío: namespace `catalog:v1:*` vaciado antes de medir; cada página se "
        "solicita una vez, sin calentamiento de esas páginas.",
        "- Caliente: las mismas páginas se precargan antes de medir; las solicitudes "
        "medidas son HIT.",
        "- Deshabilitado: `CATALOG_CACHE_ENABLED=false`; toda lectura va al origen.",
        "- Calentamiento de conexiones HTTP y precarga quedan fuera de la medición.",
        "",
        "## Entorno",
        "",
        f"- Plataforma: {result['environment']['platform']}",
        f"- CPU: {result['environment']['cpu_count']} · RAM: "
        f"{result['environment']['memory_gib']} GiB · Python: "
        f"{result['environment']['python']}",
        f"- PostgreSQL: {result['environment']['postgresql_server']} · Redis: "
        f"{result['environment']['redis_server']} · HTTPX: "
        f"{result['environment']['httpx']}",
        f"- Base: `{result['environment']['database_url']}`",
        "",
        "## Resultados por corrida",
        "",
        "| Modo | Rep | Solicitudes | Promedio ms | p50 ms | p95 ms | req/s "
        "| Error % | HIT | MISS | Hit ratio | Origen |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    names = {"disabled": "Deshabilitada", "cold": "Fría", "hot": "Caliente"}
    for mode in MODES:
        for run in result["modes"][mode]["runs"]:
            hit_ratio = run["hit_ratio"]
            hit_ratio_text = "N/A" if hit_ratio is None else f"{hit_ratio:.2%}"
            lines.append(
                f"| {names[mode]} | {run['repetition']} | {run['requests']} | "
                f"{run['avg_latency_ms']:.2f} | {run['p50_latency_ms']:.2f} | "
                f"{run['p95_latency_ms']:.2f} | {run['throughput_rps']:.2f} | "
                f"{run['error_rate']:.2%} | {run['hits']} | {run['misses']} | "
                f"{hit_ratio_text} | {run['origin_reads']} |"
            )
    lines.extend(
        [
            "",
            "## Resumen por modo",
            "",
            "| Modo | Repeticiones | Solicitudes | Promedio ms | p50 ms | p95 ms "
            "| p95 mediana de corridas ms | req/s mediana | Error % | HIT | MISS "
            "| Hit ratio | Origen |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for mode in MODES:
        summary = result["modes"][mode]["summary"]
        hit_ratio = summary["hit_ratio"]
        hit_ratio_text = "N/A" if hit_ratio is None else f"{hit_ratio:.2%}"
        lines.append(
            f"| {names[mode]} | {summary['repetitions']} | {summary['requests']} | "
            f"{summary['avg_latency_ms']:.2f} | {summary['p50_latency_ms']:.2f} | "
            f"{summary['p95_latency_ms']:.2f} | {summary['p95_median_run_ms']:.2f} | "
            f"{summary['throughput_rps_median']:.2f} | "
            f"{summary['error_rate']:.2%} | {summary['hits']} | "
            f"{summary['misses']} | {hit_ratio_text} | {summary['origin_reads']} |"
        )
    comparison = result["comparison"]
    status = "alcanzado" if comparison["target_met"] else "no alcanzado"
    lines.extend(
        [
            "",
            "## Comparación",
            "",
            f"- Mejora de p95 caliente frente a deshabilitada: "
            f"**{comparison['p95_improvement_percent']:.2f} %** "
            f"(mediana de p95 por corrida).",
            f"- Mejora de p95 fría frente a deshabilitada: "
            f"**{comparison['cold_vs_disabled_percent']:.2f} %**.",
            f"- Objetivo experimental del 20 %: **{status}**.",
            "",
            "El 20 % es una hipótesis de la planificación, no un criterio para "
            "alterar datos ni para declarar inválido el experimento.",
            "",
            "## Reproducción",
            "",
            "```sh",
            "cd services/event-service",
            "python -m venv .venv && .venv/bin/pip install -e '.[dev]'",
            "export BENCHMARK_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@127.0.0.1:PORT/DB'",
            'PATH="$PWD/.venv/bin:$PATH" python scripts/benchmark_catalog.py \\',
            '  --database-url "$BENCHMARK_DATABASE_URL" --reset \\',
            f"  --events {result['configuration']['events']} \\",
            f"  --page-size {result['configuration']['page_size']} \\",
            f"  --concurrency {result['configuration']['concurrency']} \\",
            f"  --repetitions {result['configuration']['repetitions']}",
            "```",
            "",
            "El script inicia Redis y la API en puertos loopback efímeros, aplica "
            "migraciones y reinicia la API por modo. `--reset` vacía únicamente el "
            "dataset de Event en la base indicada; debe apuntar a una base "
            "descartable. Los datos crudos por solicitud están en el JSON hermano.",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark Event public catalog")
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--events", type=int, default=3000)
    parser.add_argument("--page-size", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=8)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--redis-server", default="redis-server")
    parser.add_argument("--ttl-seconds", type=int, default=30)
    parser.add_argument("--reset", action="store_true", required=True)
    parser.add_argument(
        "--output-dir", type=Path, default=REPO_ROOT / "docs/benchmarks"
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.events < 1 or args.page_size < 1 or args.concurrency < 1:
        raise SystemExit("events, page-size and concurrency must be positive")
    if args.repetitions != 3:
        raise SystemExit("The approved experiment requires exactly 3 repetitions")
    redis_binary = shutil.which(args.redis_server)
    if redis_binary is None:
        raise SystemExit(f"redis-server not found: {args.redis_server}")
    pages = math.ceil(args.events / args.page_size)
    if pages > args.events:
        raise SystemExit("page size produces more pages than events")

    migrate(args.database_url)
    seed_events(args.database_url, args.events)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    output_json = args.output_dir / "catalog-cache-b4.json"
    output_md = args.output_dir / "catalog-cache-b4.md"
    result: dict = {
        "configuration": {
            "events": args.events,
            "pages": pages,
            "page_size": args.page_size,
            "concurrency": args.concurrency,
            "repetitions": args.repetitions,
            "ttl_seconds": args.ttl_seconds,
        },
        "modes": {mode: {"runs": []} for mode in MODES},
    }

    with tempfile.TemporaryDirectory(prefix="catalog-benchmark-") as temp_dir:
        temp_path = Path(temp_dir)
        redis_process, redis_client, redis_port = start_redis(redis_binary, temp_path)
        try:
            result["environment"] = environment_details(args.database_url, redis_client)
            for repetition in range(1, args.repetitions + 1):
                for mode in MODE_ORDERS[repetition - 1]:
                    clear_catalog_namespace(redis_client)
                    log_path = temp_path / f"{mode}-{repetition}.log"
                    api_process, log_file, api_port = start_api(
                        args.database_url,
                        redis_port,
                        cache_enabled=mode != "disabled",
                        ttl_seconds=args.ttl_seconds,
                        log_path=log_path,
                    )
                    base_url = f"http://127.0.0.1:{api_port}"
                    try:
                        with httpx.Client(
                            timeout=10,
                            limits=httpx.Limits(
                                max_connections=args.concurrency * 2,
                                max_keepalive_connections=args.concurrency,
                            ),
                        ) as client:
                            warm_pages = [1, 1, 2, 2] * args.concurrency
                            execute_pages(
                                client,
                                base_url,
                                warm_pages,
                                args.page_size,
                                args.concurrency,
                                f"warm-{mode}-{repetition}",
                            )
                            if mode == "cold":
                                clear_catalog_namespace(redis_client)
                            if mode == "hot":
                                clear_catalog_namespace(redis_client)
                                execute_pages(
                                    client,
                                    base_url,
                                    list(range(1, pages + 1)),
                                    args.page_size,
                                    args.concurrency,
                                    f"warm-page-{mode}-{repetition}",
                                )
                            rng = random.Random(1000 + repetition)
                            page_order = list(range(1, pages + 1))
                            rng.shuffle(page_order)
                            prefix = f"bench-{mode}-r{repetition}"
                            samples, wall_seconds = execute_pages(
                                client,
                                base_url,
                                page_order,
                                args.page_size,
                                args.concurrency,
                                prefix,
                            )
                            correlation_ids = {
                                f"{prefix}-{index}" for index in range(len(page_order))
                            }
                            cache = collect_cache_metrics(log_path, correlation_ids)
                            run = summarize_run(
                                mode,
                                repetition,
                                samples,
                                wall_seconds,
                                cache,
                                args.concurrency,
                            )
                            result["modes"][mode]["runs"].append(run)
                            print(
                                f"{mode} rep={repetition} requests={run['requests']} "
                                f"p95={run['p95_latency_ms']:.2f}ms "
                                f"hits={run['hits']} misses={run['misses']} "
                                f"origin={run['origin_reads']} "
                                f"errors={run['http_errors']}"
                            )
                    finally:
                        stop_process(api_process)
                        log_file.close()
        finally:
            redis_client.close()
            stop_process(redis_process)

    for mode in MODES:
        result["modes"][mode]["summary"] = aggregate_runs(result["modes"][mode]["runs"])
    disabled_p95 = result["modes"]["disabled"]["summary"]["p95_median_run_ms"]
    hot_p95 = result["modes"]["hot"]["summary"]["p95_median_run_ms"]
    cold_p95 = result["modes"]["cold"]["summary"]["p95_median_run_ms"]
    improvement = 100 * (1 - hot_p95 / disabled_p95) if disabled_p95 else 0.0
    cold_improvement = 100 * (1 - cold_p95 / disabled_p95) if disabled_p95 else 0.0
    result["comparison"] = {
        "p95_improvement_percent": improvement,
        "cold_vs_disabled_percent": cold_improvement,
        "target_percent": 20.0,
        "target_met": improvement >= 20.0,
    }

    output_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    output_md.write_text(render_markdown(result), encoding="utf-8")
    print(json.dumps(result["comparison"], indent=2))
    print(f"Wrote {output_json}")
    print(f"Wrote {output_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
