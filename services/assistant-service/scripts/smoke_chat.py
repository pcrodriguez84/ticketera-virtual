"""Dos consultas RAG opt-in con catálogo ficticio y transporte real de Gemini."""

import asyncio
from time import monotonic
from uuid import UUID, uuid4

from app.adapters.gemini import Gemini
from app.application.chat import chat
from app.infrastructure.config import Settings
from app.ports.llm import Generated
from app.tools.context import ToolContext


class CatalogFixture:
    def invoke(self, call, ctx):
        assert call["name"] == "get_recommendations"
        return dict(
            items=[
                dict(eventId=str(UUID(int=7)), title="Jazz ficticio", reason="afinidad")
            ],
            signals=["query"],
            warnings=[],
            correlationId=ctx.correlationId,
        )


class MeasuredGemini(Gemini):
    async def generate(self, *args, **kwargs):
        start = monotonic()
        result = await super().generate(*args, **kwargs)
        elapsed = round((monotonic() - start) * 1000)
        print(
            kwargs["language"],
            f"latency_ms={elapsed}",
            result.tokens if isinstance(result, Generated) else result.reason,
        )
        return result


async def main():
    adapter = MeasuredGemini(Settings(llm_provider="gemini"))
    for query in ("Recomendame jazz", "Recommend a jazz event"):
        ctx = ToolContext(uuid4(), frozenset({"CUSTOMER"}), "", str(uuid4()))
        result = await chat(query, ctx, CatalogFixture(), adapter)
        if result["warnings"] or str(UUID(int=7)) not in result["message"]:
            raise SystemExit("No se obtuvo generación con cita verificada")
        print("cita verificada")


if __name__ == "__main__":
    asyncio.run(main())
