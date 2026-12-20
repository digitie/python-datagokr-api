"""한국교통안전공단 주차정보 제공 API(15099883). 표준데이터와 응답 구조가 다르다."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, TypeVar

from pydantic import ValidationError as ModelError

from datagokr.exceptions import ApiErrorResponse, ResponseParseError, ValidationError
from datagokr.models import (
    OpenApiPage,
    ParkingFacility,
    ParkingOperation,
    ParkingRealtime,
    StandardItem,
)
from datagokr.services.pagination import parse_response
from datagokr.transport import AsyncTransport

PARKING_INFO_BASE = "https://apis.data.go.kr/B553881/Parking_v1"
T = TypeVar("T", bound=StandardItem)


class ParkingInfoService:
    def __init__(self, *, transport: AsyncTransport) -> None:
        self._transport = transport

    async def facilities(
        self,
        *,
        page_no: int = 1,
        num_of_rows: int = 100,
        sido_cd: str | None = None,
        sigungu_cd: str | None = None,
    ) -> OpenApiPage[ParkingFacility]:
        return await self._page(
            "PrkSttusInfo", ParkingFacility, page_no, num_of_rows, sido_cd, sigungu_cd
        )

    async def operations(
        self,
        *,
        page_no: int = 1,
        num_of_rows: int = 100,
        sido_cd: str | None = None,
        sigungu_cd: str | None = None,
    ) -> OpenApiPage[ParkingOperation]:
        return await self._page(
            "PrkOprInfo", ParkingOperation, page_no, num_of_rows, sido_cd, sigungu_cd
        )

    async def realtime(
        self,
        *,
        page_no: int = 1,
        num_of_rows: int = 100,
        sido_cd: str | None = None,
        sigungu_cd: str | None = None,
    ) -> OpenApiPage[ParkingRealtime]:
        return await self._page(
            "PrkRealtimeInfo", ParkingRealtime, page_no, num_of_rows, sido_cd, sigungu_cd
        )

    async def _page(
        self,
        key: str,
        model: type[T],
        page_no: int,
        num_of_rows: int,
        sido_cd: str | None,
        sigungu_cd: str | None,
    ) -> OpenApiPage[T]:
        params: dict[str, Any] = {"format": 2, "pageNo": page_no, "numOfRows": num_of_rows}
        for value in (page_no, num_of_rows):
            if type(value) is not int or not 1 <= value <= 9999:
                raise ValidationError("page_no and num_of_rows must be 1..9999")
        for name, code, size in (("sidoCd", sido_cd, 2), ("sigunguCd", sigungu_cd, 5)):
            if code is not None:
                if not isinstance(code, str) or not re.fullmatch(rf"[0-9]{{{size}}}", code):
                    raise ValidationError(f"{name} must contain {size} digits")
                params[name] = code

        payload = parse_response(
            await self._transport.get(f"{PARKING_INFO_BASE}/{key}_v1", params=params)
        )
        gateway = payload.get("OpenAPI_ServiceResponse")
        if isinstance(gateway, dict):
            header = gateway.get("cmmMsgHeader")
            if isinstance(header, dict) and header.get("returnReasonCode"):
                raise ApiErrorResponse(
                    _safe_code(header["returnReasonCode"]), "parking gateway error"
                )
        body = payload.get("response", payload)
        if (
            not isinstance(body, dict)
            or type(body.get("resultCode")) not in (str, int)
            or not str(body["resultCode"]).strip()
        ):
            raise ResponseParseError(f"{key}: missing resultCode")
        code = _safe_code(body["resultCode"])
        if code not in ("0", "00"):
            raise ApiErrorResponse(code, "parking API error")

        total = _count(body, "totalCount")
        size = _count(body, "numOfRows")
        if _count(body, "pageNo") != page_no or not size:
            raise ResponseParseError(f"{key}: invalid pagination")
        rows = body.get(key)
        if isinstance(rows, dict) and "Prk" in rows:
            rows = rows["Prk"]
            if isinstance(rows, dict):
                rows = [rows]
        if rows in (None, "") and total == 0:
            rows = []
        remaining = total - (page_no - 1) * size
        if not isinstance(rows, list) or len(rows) != max(0, min(size, remaining)):
            raise ResponseParseError(f"{key}: invalid row list or totalCount")

        items: list[T] = []
        for row in rows:
            if not isinstance(row, dict):
                raise ResponseParseError(f"{key}: invalid row")
            try:
                items.append(model.model_validate({**row, "raw": row}))
            except ModelError:
                raise ResponseParseError(f"{key}: invalid parking record") from None
        return OpenApiPage[T](items=items, page_no=page_no, num_of_rows=size, total_count=total)


def _count(body: Mapping[str, Any], key: str) -> int:
    text = str(body.get(key, "")).strip()
    if not re.fullmatch(r"[0-9]{1,12}", text):
        raise ResponseParseError(f"parking: invalid {key}")
    return int(text)


def _safe_code(value: object) -> str:
    if type(value) in (str, int):
        code = str(value).strip()
        if code in {
            "0",
            "00",
            "01",
            "02",
            "03",
            "04",
            "05",
            "10",
            "11",
            "12",
            "20",
            "21",
            "22",
            "30",
            "31",
            "32",
            "33",
            "99",
        }:
            return code
    return "UNKNOWN"
