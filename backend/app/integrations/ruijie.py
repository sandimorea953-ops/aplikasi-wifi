"""Ruijie boundary, intentionally without HTTP transport or write operations.

Endpoint paths, authentication and response schemas must be confirmed against
the account's official Open API documentation before implementing transport.
"""

from typing import Protocol

from pydantic import BaseModel, ConfigDict


class RuijieUserGroup(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: int
    name: str


class RuijieReader(Protocol):
    async def list_user_groups(self) -> tuple[RuijieUserGroup, ...]: ...


class RuijieClient:
    """Disabled adapter: cannot create, update or delete hotspot accounts."""

    async def list_user_groups(self) -> tuple[RuijieUserGroup, ...]:
        raise NotImplementedError("Ruijie transport has not been enabled")
