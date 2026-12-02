from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


class DataGoKrError(Exception):
    """Base exception for python-datagokr-api."""


class ConfigError(DataGoKrError, ValueError):
    """Raised when runtime configuration is invalid."""


class ValidationError(DataGoKrError, ValueError):
    """Raised when a caller-supplied request parameter is invalid."""


class UnknownDatasetError(DataGoKrError, KeyError):
    """Raised when a dataset slug is not recognized."""


class TransportError(DataGoKrError):
    """Raised when HTTP transport fails before an API response is parsed."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ResponseParseError(DataGoKrError):
    """정상 성공 여부나 항목 구조를 확인할 수 없는 제공기관 응답."""


class SchemaDriftError(ResponseParseError):
    """원천 응답 형식이 바뀌었다 — 모델이 기대하는 필드의 키가 응답 행 전체에서 사라졌다.

    값이 빈 것(``""``·null)은 정상이고 여기에 해당하지 않는다. 키 자체가 페이지의 **모든**
    행에서 없을 때만 낸다. 메시지·속성에는 키 이름만 싣고 값은 싣지 않는다.
    """

    def __init__(
        self,
        endpoint: str,
        missing: Mapping[str, tuple[str, ...]],
        unknown_keys: tuple[str, ...] = (),
        *,
        verified: bool = True,
    ) -> None:
        self.endpoint = endpoint
        self.verified = verified
        self.missing: dict[str, tuple[str, ...]] = dict(missing)
        self.unknown_keys = tuple(unknown_keys)
        fields = ", ".join(
            f"{name}({'|'.join(aliases)})" for name, aliases in sorted(self.missing.items())
        )
        label = "" if verified else " [unverified table]"
        message = f"{endpoint}: response schema drift{label} — missing keys for {fields}"
        if self.unknown_keys:
            message += f"; unrecognized keys: {', '.join(self.unknown_keys)}"
        super().__init__(message)

    def __reduce__(self) -> tuple[Any, ...]:
        return (
            _rebuild_schema_drift_error,
            (self.__class__, self.endpoint, self.missing, self.unknown_keys, self.verified),
        )


def _rebuild_schema_drift_error(
    cls: type[SchemaDriftError],
    endpoint: str,
    missing: dict[str, tuple[str, ...]],
    unknown_keys: tuple[str, ...],
    verified: bool,
) -> SchemaDriftError:
    return cls(endpoint, missing, unknown_keys, verified=verified)


@dataclass
class ApiErrorResponse(DataGoKrError):
    """Raised when data.go.kr returns an explicit non-normal result code."""

    code: str
    message: str
    payload: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        Exception.__init__(self, str(self))

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"

    def __reduce__(self) -> tuple[type[ApiErrorResponse], tuple[str, str, dict[str, Any] | None]]:
        return (self.__class__, (self.code, self.message, self.payload))

