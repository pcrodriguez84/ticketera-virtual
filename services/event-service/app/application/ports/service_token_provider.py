from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ServiceToken:
    bearer: str = field(repr=False)
    expires_at: int


class ServiceTokenProvider(Protocol):
    def get_token(self, correlation_id: str) -> ServiceToken: ...
