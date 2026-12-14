"""El texto libre permanece en el proceso. Las marcas duran una petición."""

import re
from dataclasses import dataclass

from app.domain.intents import Intent

WORDS = frozenset(
    "hay entradas entrada disponibilidad quedan queda para el la las los de del en "
    "a ese esa este esta evento show concierto quiero quisiera necesito reservar "
    "reservame reservá reserva reservas reservé comprar comprame comprá compré "
    "mis mi mostrame mostrar ver historial compras zona sector asiento asientos "
    "butaca butacas cantidad general numerada platea dos tres cuatro cinco seis "
    "siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete "
    "dieciocho diecinueve veinte un uno una par y o no sí por favor me que "
    "recomendame recomendás podés gustaría confirmar pagar primero segundo".split()
)

# Ante indicios de credenciales o cuerpos privados no se envía ni la proyección.
PRIVATE = re.compile(
    r"@|://|[{}=]|\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b|"
    r"\b[\w-]+\.[\w-]+\.[\w-]+\b|\b(?:bearer|basic|jwt|password|contraseña|"
    r"token|api[_ -]?key|authorization|customerid|reservationid|ticketid)\b",
    re.I,
)


@dataclass
class Projection:
    words: list[str]
    original: list[re.Match]

    @classmethod
    def create(cls, message):
        if len(message) > 600 or PRIVATE.search(message):
            return None
        original = list(re.finditer(r"[\w-]+", message))
        if not original:
            return None
        words = []
        for i, word in enumerate(original):
            lower = word[0].lower()
            units = {"entrada", "entradas", "asiento", "asientos", "butacas"}
            quantity = (
                re.fullmatch(r"[1-9][0-9]?", lower)
                and i + 1 < len(original)
                and original[i + 1][0].lower() in units
            )
            if lower in WORDS or quantity:
                words.append(lower)
            else:
                words.append(f"X{i}")
        return cls(words, original)

    def _restore(self, value):
        if not value:
            return ""
        span = value.split()
        for i in range(len(self.words)):
            if self.words[i : i + len(span)] == span:
                first, last = self.original[i], self.original[i + len(span) - 1]
                return first.string[first.start() : last.end()]
        raise ValueError("Fragmento no presente en el turno")

    def decode(self, text):
        intent = Intent.model_validate_json(text)
        data = intent.model_dump()
        data.update(
            event=self._restore(intent.event),
            zone=self._restore(intent.zone),
            seatCodes=[self._restore(seat) for seat in intent.seatCodes],
        )
        return Intent.model_validate(data)
