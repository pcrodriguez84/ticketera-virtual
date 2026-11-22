from typing import Protocol


class ServiceTokenProvider(Protocol):
    def get_token(self) -> str: ...
