"""원천 응답 형식 변경(schema drift) 감지.

data.go.kr 원천은 필드 이름을 예고 없이 바꾼다(예: 2026-09 휴게소 표준데이터 ``routeNm`` →
``roadRouteNm``). 모델 필드는 모두 ``None`` 기본값이라 옛 이름만 읽는 파서는 오류 없이 모든 행을
``None``으로 채운다. 여기서는 **키 부재와 값 비어 있음을 구분**한다.

- 값이 빈 것(``""``·null)은 정상이다 — 원천이 키를 보냈다.
- 한 페이지(응답)의 행이 1개 이상인데 어떤 기대 필드의 alias가 **모든 행에서** 키로 없으면
  형식 변경이다. 일부 행에서만 없는 것은 희소 필드라 정상이다.
- 알려진 alias 밖의 새 키는 그것만으로 실패시키지 않는다(원천이 필드를 더하는 건 흔하다).
  형식 변경을 낼 때 메시지에 같이 싣는다(사라진 이름과 닮은 키 먼저, 최대 10개) — 바뀐 이름을
  찾는 단서다.

기대 필드 표는 모델의 ``model_fields``(alias와 필드명)에서 만들고, 원천 명세상 통째로 없을 수
있는 필드는 service가 ``optional``로 명시해 뺀다.
"""

from __future__ import annotations

import difflib
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

from datagokr.exceptions import SchemaDriftError

SchemaDriftMode = Literal["raise", "warn"]
"""``raise``(기본) — :class:`SchemaDriftError`. ``warn`` — :class:`SchemaDriftWarning`만 낸다."""

SCHEMA_DRIFT_MODES: frozenset[str] = frozenset({"raise", "warn"})
MAX_UNKNOWN_KEYS = 10
_IGNORED_KEYS = frozenset({"raw"})


class SchemaDriftWarning(UserWarning):
    """``schema_drift="warn"``일 때 형식 변경을 알리는 경고."""


def validate_mode(mode: str) -> SchemaDriftMode:
    if mode not in SCHEMA_DRIFT_MODES:
        raise ValueError("schema_drift must be 'raise' or 'warn'")
    return "raise" if mode == "raise" else "warn"


@dataclass(frozen=True, slots=True)
class FieldTable:
    """기대 필드 표. ``expected``는 검사 대상, ``known``은 모델이 아는 모든 원천 키다."""

    expected: Mapping[str, tuple[str, ...]]
    known: frozenset[str]


def expected_fields(model_type: type[BaseModel], *, optional: Iterable[str] = ()) -> FieldTable:
    """모델 필드 → 원천 키 alias 목록. ``optional``은 원천이 통째로 안 보낼 수 있는 필드다."""
    skip = set(optional)
    unknown = skip - set(model_type.model_fields)
    if unknown:
        raise ValueError(f"unknown optional fields for {model_type.__name__}: {sorted(unknown)}")
    table: dict[str, tuple[str, ...]] = {}
    known: set[str] = set(_IGNORED_KEYS)
    for name, info in model_type.model_fields.items():
        if name in _IGNORED_KEYS:
            continue
        aliases = [info.alias] if info.alias else []
        if name not in aliases:
            aliases.append(name)
        known.update(aliases)
        if name not in skip:
            table[name] = tuple(aliases)
    return FieldTable(expected=table, known=frozenset(known))


def check_schema_drift(
    rows: Sequence[Mapping[str, Any]],
    *,
    endpoint: str,
    fields: FieldTable,
    mode: SchemaDriftMode = "raise",
) -> None:
    """한 페이지의 원천 행에서 기대 필드 키가 통째로 사라졌는지 본다."""
    if not rows:
        return
    present: set[str] = set()
    for row in rows:
        present.update(str(key) for key in row)
    missing = {
        name: aliases
        for name, aliases in fields.expected.items()
        if not any(alias in present for alias in aliases)
    }
    if not missing:
        return
    unknown = _rank_unknown(
        sorted(present - fields.known),
        [alias for aliases in missing.values() for alias in aliases],
    )
    error = SchemaDriftError(endpoint, missing, unknown)
    if mode == "raise":
        raise error
    warnings.warn(str(error), SchemaDriftWarning, stacklevel=3)


def _rank_unknown(unknown: list[str], missing_aliases: list[str]) -> tuple[str, ...]:
    """처음 보는 키 중 사라진 alias와 닮은 것을 앞에 둔다 — 바뀐 이름 후보다."""
    lowered = {key.lower(): key for key in unknown}
    similar: list[str] = []
    for alias in missing_aliases:
        for match in difflib.get_close_matches(alias.lower(), list(lowered), n=3, cutoff=0.6):
            if lowered[match] not in similar:
                similar.append(lowered[match])
    rest = [key for key in unknown if key not in similar]
    return tuple((similar + rest)[:MAX_UNKNOWN_KEYS])
