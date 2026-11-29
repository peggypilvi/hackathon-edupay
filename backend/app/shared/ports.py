"""Provider boundaries. No external calls are registered by the starter."""

from typing import Protocol


class DocumentExtractor(Protocol):
    async def extract(self, *, content: bytes, mime_type: str) -> dict: ...


class ExchangeRateProvider(Protocol):
    async def get_rates(self, *, currencies: tuple[str, ...]) -> list[dict]: ...


class OfferProvider(Protocol):
    async def get_offers(self, *, currency: str) -> list[dict]: ...
