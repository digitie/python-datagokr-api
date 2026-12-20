from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from types import TracebackType
from typing import Any

import httpx

from datagokr._ratelimit import AsyncTokenBucket
from datagokr._schema_drift import SchemaDriftMode, validate_mode
from datagokr.catalog import get_api_catalog_entry
from datagokr.config import DataGoKrConfig
from datagokr.debug import DebugRun, debug_error, jsonable, redact_sensitive
from datagokr.services import (
    AgriWeatherService,
    CityParkService,
    CulturalFestivalService,
    KwaterSluiceService,
    MuseumArtGalleryService,
    ParkingInfoService,
    ParkingLotService,
    RecreationForestService,
    RuralExperienceVillageService,
    SpecialStreetService,
    TagoExpressBusService,
    TagoIntercityBusService,
    TagoTrainService,
    TouristAttractionService,
    TraditionalMarketService,
)
from datagokr.services.file_data import FileDataService
from datagokr.transport import AsyncHttpxTransport


class DataGoKrClient:
    """서비스별 async 조회를 제공한다. async with 또는 aclose()로 연결을 닫는다."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        max_rps: float = 5.0,
        rate_limiter: AsyncTokenBucket | None = None,
        schema_drift: SchemaDriftMode = "raise",
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """``schema_drift``: 원천 응답에서 모델 필드의 키가 페이지 전체에서 사라졌을 때의 처리.

        기본 ``"raise"``는 :class:`datagokr.exceptions.SchemaDriftError`를 낸다. ``"warn"``은
        :class:`datagokr.SchemaDriftWarning`만 내고 계속한다(해당 필드는 ``None``이 된다).

        ``http_transport``: 모든 HTTP 호출(서비스키 Open API·공개 파일 다운로드, redirect 포함)이
        지나갈 httpx transport(예: 호출 로그 래퍼). 라이브러리의 timeout·redirect 설정은 그대로다.
        **빌려 쓴다** — ``aclose()``가 닫지 않으므로 호출자가 닫는다. 연결 한도·재시도 같은
        transport 수준 옵션은 호출자가 정한다. 생략하면 종전과 같은 기본 transport를 쓴다.
        """
        drift = validate_mode(schema_drift)
        self.config = DataGoKrConfig.from_env(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout,
            max_rps=max_rps,
        )
        self._transport = AsyncHttpxTransport(
            self.config, rate_limiter=rate_limiter, http_transport=http_transport,
        )
        # 공개 파일 다운로드에는 설정된 서비스키도 보내지 않는다. TPS 예산은 공유한다.
        self._public_transport = AsyncHttpxTransport(
            replace(self.config, api_key=None),
            rate_limiter=self._transport.rate_limiter,
            http_transport=http_transport,
        )
        self.museum_art = MuseumArtGalleryService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.parking_info = ParkingInfoService(transport=self._transport)
        self.parking = ParkingLotService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.tourist_attraction = TouristAttractionService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.festival = CulturalFestivalService(transport=self._transport, schema_drift=drift)
        self.special_street = SpecialStreetService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.traditional_market = TraditionalMarketService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.city_park = CityParkService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.rural_experience_village = RuralExperienceVillageService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.recreation_forest = RecreationForestService(
            transport=self._transport,
            public_transport=self._public_transport,
            schema_drift=drift,
        )
        self.file_data = FileDataService(
            transport=self._transport, public_transport=self._public_transport,
        )
        self.agri_weather = AgriWeatherService(transport=self._transport, schema_drift=drift)
        self.kwater_sluice = KwaterSluiceService(transport=self._transport, schema_drift=drift)
        self.express_bus = TagoExpressBusService(transport=self._transport, schema_drift=drift)
        self.intercity_bus = TagoIntercityBusService(transport=self._transport, schema_drift=drift)
        self.train = TagoTrainService(transport=self._transport, schema_drift=drift)
        self.closed = False

    async def save_to_local(self, file_path: str, content: bytes) -> None:
        """바이트를 로컬 파일에 비동기로 저장한다."""
        from datagokr.storage import save_to_local as _save_local

        await _save_local(file_path, content)

    async def save_to_rustfs(
        self,
        file_path: str,
        content: bytes,
        *,
        bucket: str | None = None,
        object_key: str | None = None,
        region_name: str | None = None,
        endpoint_url: str | None = None,
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
    ) -> None:
        """로컬 파일과 RustFS에 비동기로 저장한다. 생략한 옵션은 설정에서 가져온다."""
        from datagokr.storage import save_to_rustfs as _save_rustfs

        await _save_rustfs(
            file_path,
            content,
            bucket=(bucket or self.config.rustfs_bucket),
            object_key=object_key,
            region_name=(region_name or self.config.rustfs_region_name),
            endpoint_url=(endpoint_url or self.config.rustfs_endpoint_url),
            access_key_id=(access_key_id or self.config.rustfs_access_key_id),
            secret_access_key=(secret_access_key or self.config.rustfs_secret_access_key),
        )

    async def debug_fetch(
        self,
        service_key: str,
        *,
        params: Mapping[str, Any] | None = None,
        page_no: int = 1,
        num_of_rows: int = 10,
        response_type: str = "json",
    ) -> DebugRun:
        """카탈로그 메타데이터로 라우팅해 임의 API를 실행하고 디버그 정보를 반환합니다.

        `service_key`는 `datagokr.catalog.get_api_catalog()`가 반환하는 항목의
        `key`입니다. 이 메서드는 어떤 API를 호출할지 카탈로그의
        `service_attr`/`list_method`/`bound_args`로만 결정하며, 함수명별
        `if/elif` 분기는 두지 않는다 — 새 API는 카탈로그에 항목을 추가하는 것만으로
        여기서 실행 가능해야 한다.
        """

        entry = get_api_catalog_entry(service_key)
        input_data = redact_sensitive(
            {
                "service_key": entry.key,
                "params": dict(params or {}),
                "page_no": page_no,
                "num_of_rows": num_of_rows,
                "response_type": response_type,
            }
        )
        trace: list[str] = [
            f"카탈로그 조회: {entry.key} ({entry.title})",
            f"data_source: {entry.data_source}",
            f"endpoint: {entry.endpoint}",
        ]

        service = _resolve_attr_path(self, entry.service_attr)
        method = getattr(service, entry.list_method)

        call_kwargs: dict[str, Any] = dict(entry.bound_args)
        call_kwargs["page_no"] = page_no
        call_kwargs[entry.num_rows_kwarg] = num_of_rows
        if entry.supports_response_type:
            call_kwargs["response_type"] = response_type
        for key, value in (params or {}).items():
            if value not in (None, ""):
                call_kwargs[key] = value

        request = {
            "method": "GET",
            "endpoint": entry.endpoint,
            "call": f"{entry.service_attr}.{entry.list_method}",
            "kwargs": redact_sensitive(jsonable(call_kwargs)),
        }
        trace.append(f"호출: {entry.service_attr}.{entry.list_method}(**kwargs)")

        try:
            page = await method(**call_kwargs)
        except Exception as exc:
            trace.append(f"실행 실패: {exc.__class__.__name__}")
            return DebugRun(
                function=entry.key,
                input=input_data,
                request=request,
                response={},
                parsed=None,
                processed=None,
                trace=tuple(trace),
                error=debug_error(exc),
                catalog=entry,
            )

        trace.append(f"응답 item {len(page)}건 파싱 완료")
        response = {"status_code": 200, "body": jsonable(page)}
        return DebugRun(
            function=entry.key,
            input=input_data,
            request=request,
            response=response,
            parsed=page,
            processed=list(page.items),
            trace=tuple(trace),
            catalog=entry,
        )

    async def __aenter__(self) -> DataGoKrClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        try:
            await self._transport.aclose()
        finally:
            try:
                await self._public_transport.aclose()
            finally:
                self.closed = True


def _resolve_attr_path(root: object, dotted_path: str) -> Any:
    """`"kwater_sluice.hourly"` 같은 점(.) 구분 속성 경로를 따라가 값을 찾습니다."""

    value: Any = root
    for part in dotted_path.split("."):
        value = getattr(value, part)
    return value

