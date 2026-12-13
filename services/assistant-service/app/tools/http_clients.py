"""Fixed-destination HTTP adapters. No URLs or identities come from the LLM."""

import httpx
from jsonschema import ValidationError

from .errors import ToolError


class ReadClient:
    def __init__(self, client: httpx.Client, contracts, service):
        self.client, self.contracts, self.service = client, contracts, service

    def get(self, path, ctx, schema, *, params=None, private=False):
        headers = {"X-Correlation-ID": ctx.correlationId}
        if private:
            headers["Authorization"] = f"Bearer {ctx.bearer}"
        try:
            response = self.client.get(
                path, params=params, headers=headers, timeout=3, follow_redirects=False
            )
        except httpx.HTTPError as exc:
            raise ToolError(
                503, f"{self.service.upper()}_UNAVAILABLE", "Dependencia no disponible."
            ) from exc
        if response.status_code != 200:
            status = response.status_code
            if status not in (401, 403, 404, 422):
                status = 503
            raise ToolError(
                status,
                f"{self.service.upper()}_ERROR",
                "La consulta no pudo completarse.",
            )
        try:
            value = response.json()
            self.contracts.validate(
                f"{self.service}-openapi.yaml", f"/components/schemas/{schema}", value
            )
            return value
        except (ValueError, ValidationError) as exc:
            # Invalid remote data never becomes an empty successful result.
            raise ToolError(
                503, "INVALID_UPSTREAM_RESPONSE", "Respuesta de dependencia inválida."
            ) from exc


class Catalog:
    def __init__(self, reader):
        self.reader = reader

    def list(self, args, ctx):
        return self.reader.get(
            "/v1/events",
            ctx,
            "EventList",
            params={"page": args.get("page", 1), "pageSize": args.get("pageSize", 20)},
        )

    def detail(self, event_id, ctx):
        return self.reader.get(f"/v1/events/{event_id}", ctx, "Event")


class History:
    def __init__(self, reader):
        self.reader = reader

    def page(self, args, ctx):
        return self.reader.get(
            "/v1/purchases", ctx, "PurchasePage", params=args, private=True
        )

    def availability(self, event_id, ctx):
        return self.reader.get(
            f"/v1/events/{event_id}/availability", ctx, "Availability"
        )
