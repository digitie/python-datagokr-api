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

## 식별 키와 값 키

"모든 행에서 없다"는 행이 1개뿐인 페이지(마지막 페이지, ``num_of_rows=1``, 단건 조회)에서는
"이 행에 없다"와 같아진다. 그래서 표를 둘로 나눈다.

- 식별 키(:data:`IDENTITY_FIELDS` — id·이름·운행 시각처럼 행마다 반드시 오는 키): 행 수와
  무관하게 항상 검사한다.
- 값 키(그 밖 — 요금·등급·주소·시설 정보 등 값이 없으면 원천이 키째 뺄 수 있는 키): 페이지
  행이 :data:`MIN_ROWS_FOR_VALUE_KEYS`(3)개 이상일 때만 검사한다. 행 1~2개 페이지에서는 희소
  필드와 형식 변경을 구분할 근거가 부족하다.

## 검증된 표와 미검증 표

- 검증(``verified=True``, 기본): 실제 응답 표본으로 키가 온다는 것을 확인한 표. 키가 사라지면
  클라이언트 모드(기본 ``schema_drift="raise"``)를 따른다. 포털 공개 파일 8종·TAGO 12종이다
  (``tests/data/live_2026-12-02/``).
- 미검증(``verified=False``): 이 저장소의 운영 키로 호출하지 못해(403) 모델 alias·출력결과
  명세로만 아는 표. 추측이 틀렸을 수 있으므로 키가 사라져도 모드와 무관하게
  :class:`SchemaDriftWarning` 경고만 낸다. 표준데이터 Open API 9종(도시공원·휴양림 포함)·농업기상·
  수문이다.

미검증 표를 검증으로 올리는 법:

1. 그 서비스가 활용승인된 키로 읽기 전용 GET을 한두 번 해 실제 응답을 뜬다(키는 출력하지 않고,
   응답 본문의 키도 지운다).
2. 행 몇 개를 ``tests/data/live_<YYYY-MM-DD>/``에 남긴다(개인 이름 같은 값은 가린다).
3. service 생성에서 ``schema_verified=False``를 지운다(표준데이터는
   ``StandardOpenApiService``의 기본값, 농업기상·수문은 ``services/openapi.py``의 facade).
   실측과 다른 alias는 모델에서 실측에 맞추고, 원천이 통째로 안 보내는 필드는
   ``optional_fields``로 옮긴다.
4. ``tests/unit/test_schema_drift.py``에 새 표본이 현재 표와 맞는다는 시험을 더하고,
   ``UNVERIFIED_SERVICES``에서 그 service를 뺀다.
"""

from __future__ import annotations

import difflib
import logging
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel

from datagokr.exceptions import SchemaDriftError

SchemaDriftMode = Literal["raise", "warn"]
"""``raise``(기본) — :class:`SchemaDriftError`. ``warn`` — :class:`SchemaDriftWarning`만 낸다."""

SCHEMA_DRIFT_MODES: frozenset[str] = frozenset({"raise", "warn"})
MAX_UNKNOWN_KEYS = 10
MIN_ROWS_FOR_VALUE_KEYS = 3
"""값 키를 검사하는 최소 페이지 행 수. 식별 키는 행 1개부터 검사한다."""

#: 형식 변경은 ``warnings``(기본 필터는 같은 위치 경고를 한 번만 보여 준다)와 별도로
#: 이 logger에 매번 WARNING으로 남긴다(값 없는 같은 메시지). 장기 수집기는 이 logger를 본다.
logger = logging.getLogger("datagokr")

IDENTITY_FIELDS: Mapping[str, frozenset[str]] = {
    "PublicMuseumArtGallery": frozenset({"fclty_nm"}),
    "PublicParkingLot": frozenset({"prkplce_no", "prkplce_nm"}),
    "PublicTouristAttraction": frozenset({"trrsrt_nm"}),
    "PublicSpecialStreet": frozenset({"stret_nm"}),
    "PublicTraditionalMarket": frozenset({"mrkt_nm"}),
    "PublicCityPark": frozenset({"manage_no", "park_nm"}),
    "PublicRuralExperienceVillage": frozenset({"exprn_vilage_nm"}),
    # 휴양림은 관리번호가 없어 소비자가 휴양림명·시도명으로 자연키를 만든다 — 둘 다 식별 키다.
    "PublicRecreationForest": frozenset({"rcrfrst_nm", "ctprvn_nm"}),
    "PublicCulturalFestival": frozenset({"fstvl_nm"}),
    "AgriWeatherObservationStation": frozenset({"obsr_spot_code", "obsr_spot_nm"}),
    "KwaterSluiceRecord": frozenset({"obsrdt"}),
    "TagoBusTerminal": frozenset({"terminal_id", "terminal_name"}),
    "TagoBusCity": frozenset({"city_code", "city_name"}),
    "TagoBusClass": frozenset({"grade_id", "grade_name"}),
    "TagoBusTimetable": frozenset(
        {"route_id", "dep_place_name", "arr_place_name", "dep_planned_time", "arr_planned_time"}
    ),
    "TagoTrainStation": frozenset({"station_id", "station_name"}),
    "TagoTrainCity": frozenset({"city_code", "city_name"}),
    "TagoTrainClass": frozenset({"grade_id", "grade_name"}),
    "TagoTrainTimetable": frozenset(
        {"train_number", "dep_place_name", "arr_place_name", "dep_planned_time",
         "arr_planned_time"}
    ),
}
"""모델별 식별 키. 운임(``charge``·``adultcharge``)·운행편 등급(``gradeNm``·
``traingradename``)·주소·시설 정보는 값 키다."""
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
    verified: bool = True
    identity: frozenset[str] = frozenset()


def expected_fields(
    model_type: type[BaseModel], *, optional: Iterable[str] = (), verified: bool = True
) -> FieldTable:
    """모델 필드 → 원천 키 alias 목록. ``optional``은 원천이 통째로 안 보낼 수 있는 필드다."""
    skip = set(optional)
    identity = IDENTITY_FIELDS.get(model_type.__name__)
    if identity is None:
        raise ValueError(f"no identity fields declared for {model_type.__name__}")
    unknown = (skip | identity) - set(model_type.model_fields)
    if unknown:
        raise ValueError(f"unknown fields for {model_type.__name__}: {sorted(unknown)}")
    if skip & identity:
        raise ValueError(f"identity fields cannot be optional: {sorted(skip & identity)}")
    table: dict[str, tuple[str, ...]] = {}
    known: set[str] = set(_IGNORED_KEYS)
    for name, info in model_type.model_fields.items():
        if name in _IGNORED_KEYS:
            continue
        aliases: list[str] = []
        if info.alias:
            aliases.append(info.alias)
        if isinstance(info.validation_alias, AliasChoices):
            for choice in info.validation_alias.choices:
                if isinstance(choice, str) and choice not in aliases:
                    aliases.append(choice)
        elif isinstance(info.validation_alias, str) and info.validation_alias not in aliases:
            aliases.append(info.validation_alias)
        if name not in aliases:
            aliases.append(name)
        known.update(aliases)
        if name not in skip:
            table[name] = tuple(aliases)
    return FieldTable(
        expected=table, known=frozenset(known), verified=verified, identity=identity
    )


def check_schema_drift(
    rows: Sequence[Mapping[str, Any]],
    *,
    endpoint: str,
    fields: FieldTable,
    mode: SchemaDriftMode = "raise",
) -> None:
    """한 페이지의 원천 행에서 기대 필드 키가 통째로 사라졌는지 본다.

    식별 키는 항상, 값 키는 행이 :data:`MIN_ROWS_FOR_VALUE_KEYS`개 이상일 때만 본다.
    """
    if not rows:
        return
    check_values = len(rows) >= MIN_ROWS_FOR_VALUE_KEYS
    present: set[str] = set()
    for row in rows:
        present.update(str(key) for key in row)
    missing = {
        name: aliases
        for name, aliases in fields.expected.items()
        if (check_values or name in fields.identity)
        and not any(alias in present for alias in aliases)
    }
    if not missing:
        return
    unknown = _rank_unknown(
        sorted(present - fields.known),
        [alias for aliases in missing.values() for alias in aliases],
    )
    error = SchemaDriftError(endpoint, missing, unknown, verified=fields.verified)
    logger.warning(str(error))
    # 미검증 표는 추측이 틀렸을 수 있으므로 모드와 무관하게 경고만 낸다.
    if mode == "raise" and fields.verified:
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
