"""Smoke manual: python -m scripts.smoke_gemini. Una solicitud con datos ficticios."""

import asyncio
from uuid import uuid4

from app.adapters.gemini import Gemini
from app.infrastructure.config import Settings
from app.ports.llm import PublicSource, Unavailable


async def main():
    settings = Settings(llm_provider="gemini")
    result = await Gemini(settings).generate(
        (PublicSource(uuid4(), "Concierto ficticio de piano"),), cid=str(uuid4())
    )
    if isinstance(result, Unavailable):
        raise SystemExit(f"degradado: {result.reason}")
    print(f"generación ok; modelo={settings.llm_model}; {result.tokens}")


if __name__ == "__main__":
    asyncio.run(main())
