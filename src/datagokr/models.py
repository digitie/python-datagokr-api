from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any, Generic, TypeVar

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

_INT_TEXT_RE = re.compile(r"[0-9]+")


class DataGoKrModel(BaseModel):
    """Base Pydantic model for public data.go.kr payloads."""

    model_config = ConfigDict(
        allow_inf_nan=False,
        extra="allow",
        populate_by_name=True,
        str_strip_whitespace=True,
    )

    @field_validator("*", mode="before")
    @classmethod
    def _blank_string_to_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value


T = TypeVar("T")


class StandardPage(DataGoKrModel, Generic[T]):
    """Uniform container for standard open API list responses."""

    total_count: int = 0
    page_no: int = 1
    num_of_rows: int = 100
    items: list[T] = Field(default_factory=list)

    @property
    def total_pages(self) -> int:
        if self.num_of_rows <= 0:
            return 0
        return (self.total_count + self.num_of_rows - 1) // self.num_of_rows

    def __len__(self) -> int:
        return len(self.items)


class StandardItem(DataGoKrModel):
    raw: dict[str, Any] = Field(default_factory=dict)

    @field_validator("raw", mode="before")
    @classmethod
    def _default_raw(cls, value: Any) -> dict[str, Any]:
        return dict(value) if isinstance(value, dict) else {}


class OpenApiPage(DataGoKrModel, Generic[T]):
    """Uniform container for non-standard data.go.kr OpenAPI list responses."""

    total_count: int | None = None
    page_no: int = 1
    num_of_rows: int = 10
    items: list[T] = Field(default_factory=list)

    @property
    def total_pages(self) -> int:
        if self.total_count is None or self.num_of_rows <= 0:
            return 0
        return (self.total_count + self.num_of_rows - 1) // self.num_of_rows

    def __len__(self) -> int:
        return len(self.items)


class PublicMuseumArtGallery(StandardItem):
    fclty_nm: str | None = Field(default=None, alias="fcltyNm")
    fclty_type: str | None = Field(default=None, alias="fcltyType")
    rdnmadr: str | None = None
    lnmadr: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    oper_phone_number: str | None = Field(default=None, alias="operPhoneNumber")
    oper_institution_nm: str | None = Field(default=None, alias="operInstitutionNm")
    homepage_url: str | None = Field(default=None, alias="homepageUrl")
    fclty_info: str | None = Field(default=None, alias="fcltyInfo")
    weekday_oper_open_hhmm: str | None = Field(default=None, alias="weekdayOperOpenHhmm")
    weekday_oper_colse_hhmm: str | None = Field(default=None, alias="weekdayOperColseHhmm")
    holiday_oper_open_hhmm: str | None = Field(default=None, alias="holidayOperOpenHhmm")
    holiday_close_open_hhmm: str | None = Field(default=None, alias="holidayCloseOpenHhmm")
    rstde_info: str | None = Field(default=None, alias="rstdeInfo")
    adult_chrge: int | None = Field(default=None, alias="adultChrge")
    yngbgs_chrge: int | None = Field(default=None, alias="yngbgsChrge")
    child_chrge: int | None = Field(default=None, alias="childChrge")
    etc_chrge_info: str | None = Field(default=None, alias="etcChrgeInfo")
    fclty_intrcn: str | None = Field(default=None, alias="fcltyIntrcn")
    trnsport_info: str | None = Field(default=None, alias="trnsportInfo")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    institution_nm: str | None = Field(default=None, alias="institutionNm")
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    instt_nm: str | None = None


class PublicParkingLot(StandardItem):
    prkplce_no: str | None = Field(default=None, alias="prkplceNo")
    prkplce_nm: str | None = Field(default=None, alias="prkplceNm")
    prkplce_se: str | None = Field(default=None, alias="prkplceSe")
    prkplce_type: str | None = Field(default=None, alias="prkplceType")
    rdnmadr: str | None = None
    lnmadr: str | None = None
    prkcmprt: int | None = None
    feeding_se: str | None = Field(default=None, alias="feedingSe")
    enforce_se: str | None = Field(default=None, alias="enforceSe")
    oper_day: str | None = Field(default=None, alias="operDay")
    weekday_oper_open_hhmm: str | None = Field(default=None, alias="weekdayOperOpenHhmm")
    weekday_oper_colse_hhmm: str | None = Field(default=None, alias="weekdayOperColseHhmm")
    sat_oper_oper_open_hhmm: str | None = Field(default=None, alias="satOperOperOpenHhmm")
    sat_oper_close_hhmm: str | None = Field(default=None, alias="satOperCloseHhmm")
    holiday_oper_open_hhmm: str | None = Field(default=None, alias="holidayOperOpenHhmm")
    holiday_close_open_hhmm: str | None = Field(default=None, alias="holidayCloseOpenHhmm")
    parkingchrge_info: str | None = Field(default=None, alias="parkingchrgeInfo")
    # 시간 필드는 live 데이터에 분수값이 존재한다 (예: addUnitTime='0.5' — #6).
    basic_time: float | None = Field(default=None, alias="basicTime")
    basic_charge: int | None = Field(default=None, alias="basicCharge")
    add_unit_time: float | None = Field(default=None, alias="addUnitTime")
    add_unit_charge: int | None = Field(default=None, alias="addUnitCharge")
    day_cmmtkt_adj_time: float | None = Field(default=None, alias="dayCmmtktAdjTime")
    day_cmmtkt: int | None = Field(default=None, alias="dayCmmtkt")
    month_cmmtkt: int | None = Field(default=None, alias="monthCmmtkt")
    metpay: str | None = None
    spcmnt: str | None = None
    institution_nm: str | None = Field(default=None, alias="institutionNm")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    latitude: float | None = None
    longitude: float | None = None
    pwdbs_ppk_zone_yn: str | None = Field(default=None, alias="pwdbsPpkZoneYn")
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = Field(default=None, alias="insttCode")
    instt_nm: str | None = Field(default=None, alias="insttNm")

    @field_validator(
        "prkcmprt",
        "basic_charge",
        "add_unit_charge",
        "day_cmmtkt",
        "month_cmmtkt",
        mode="before",
    )
    @classmethod
    def _lenient_int(cls, value: Any) -> Any:
        # 요금/수치 필드는 live 데이터에 자유 표기가 존재한다 (예: addUnitCharge='200+400' — #8).
        # 산술 평가(200+400=600)는 구간별 요금 병기를 왜곡하므로 비숫자는 None으로 두고,
        # 원본 표기는 StandardItem.raw에 보존된다.
        return _lenient_int_value(value)


class PublicTouristAttraction(StandardItem):
    trrsrt_nm: str | None = Field(default=None, alias="trrsrtNm")
    trrsrt_se: str | None = Field(default=None, alias="trrsrtSe")
    rdnmadr: str | None = None
    lnmadr: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    ar: float | None = None
    cnvnnc_fclty: str | None = Field(default=None, alias="cnvnncFclty")
    stayng_info: str | None = Field(default=None, alias="stayngInfo")
    mvm_amsmt_fclty: str | None = Field(default=None, alias="mvmAmsmtFclty")
    recrt_cltur_fclty: str | None = Field(default=None, alias="recrtClturFclty")
    hospitality_fclty: str | None = Field(default=None, alias="hospitalityFclty")
    sport_fclty: str | None = Field(default=None, alias="sportFclty")
    appn_date: date | None = Field(default=None, alias="appnDate")
    aceptnc_co: int | None = Field(default=None, alias="aceptncCo")
    prkplce_co: int | None = Field(default=None, alias="prkplceCo")
    trrsrt_intrcn: str | None = Field(default=None, alias="trrsrtIntrcn")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    institution_nm: str | None = Field(default=None, alias="institutionNm")
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    instt_nm: str | None = None
    """제공기관명 — 공개 파일에만 있다."""

    # 공개 파일은 기형 행 하나로 전체를 거부한다. 면적·수용인원·주차면수·날짜는 지자체가 직접
    # 입력한 값이라 비숫자·비ISO 표기가 행 전체를 버리게 두지 않는다(원문은 raw).
    @field_validator("aceptnc_co", "prkplce_co", mode="before")
    @classmethod
    def _lenient_int(cls, value: Any) -> Any:
        return _lenient_int_value(value)

    @field_validator("latitude", "longitude", "ar", mode="before")
    @classmethod
    def _lenient_float(cls, value: Any) -> Any:
        return _lenient_float_value(value)

    @field_validator("appn_date", "reference_date", mode="before")
    @classmethod
    def _lenient_date(cls, value: Any) -> Any:
        return _lenient_date_value(value)


class PublicSpecialStreet(StandardItem):
    stret_nm: str | None = Field(default=None, alias="stretNm")
    stret_intrcn: str | None = Field(default=None, alias="stretIntrcn")
    rdnmadr: str | None = None
    lnmadr: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    stret_lt: float | None = Field(default=None, alias="stretLt")
    stor_number: int | None = Field(default=None, alias="storNumber")
    appn_year: int | None = Field(default=None, alias="appnYear")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    institution_nm: str | None = Field(default=None, alias="institutionNm")
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    instt_nm: str | None = None

    @field_validator("stor_number", "appn_year", mode="before")
    @classmethod
    def _lenient_int(cls, value: Any) -> Any:
        # 공개 파일은 기형 행 하나로 전체를 거부한다 — 지자체 입력 숫자는 None으로 둔다(원문 raw).
        return _lenient_int_value(value)

    @field_validator("latitude", "longitude", "stret_lt", mode="before")
    @classmethod
    def _lenient_float(cls, value: Any) -> Any:
        return _lenient_float_value(value)


def _lenient_int_value(value: Any) -> Any:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        return int(text) if _INT_TEXT_RE.fullmatch(text) else None
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value.is_integer() else None
    return value


def _lenient_float_value(value: Any) -> Any:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if isinstance(value, int | float):
        number = float(value)
        return number if math.isfinite(number) else None
    return value


_DATE_FORMATS = ("%Y-%m-%d", "%Y%m%d", "%Y.%m.%d", "%Y/%m/%d")


def _lenient_date_value(value: Any) -> Any:
    """ISO·``YYYYMMDD``·점·빗금 표기 날짜. 그 밖의 문자열은 None(원문은 raw)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
    return None


class PublicTraditionalMarket(StandardItem):
    """전국전통시장표준데이터(15012894) 1행. 필드명은 공식 응답 명세 그대로다.

    안정 관리번호 컬럼이 없다 — `instt_code`는 제공기관(지자체) 코드라 같은 기관의
    시장 여러 곳이 공유한다. 호출자는 시장명과 주소로 자연키를 만든다.
    """

    mrkt_nm: str | None = Field(default=None, alias="mrktNm")
    mrkt_type: str | None = Field(default=None, alias="mrktType")
    rdnmadr: str | None = None
    lnmadr: str | None = None
    mrkt_estbl_cycle: str | None = Field(default=None, alias="mrktEstblCycle")
    latitude: float | None = None
    longitude: float | None = None
    stor_number: int | None = Field(default=None, alias="storNumber")
    trtmnt_prdlst: str | None = Field(default=None, alias="trtmntPrdlst")
    use_gcct: str | None = Field(default=None, alias="useGcct")
    homepage_url: str | None = Field(default=None, alias="homepageUrl")
    pblic_toilet_yn: str | None = Field(default=None, alias="pblicToiletYn")
    prkplce_yn: str | None = Field(default=None, alias="prkplceYn")
    estbl_year: int | None = Field(default=None, alias="estblYear")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    instt_nm: str | None = None
    """제공기관명 — 공개 파일에만 있다(Open API 응답 명세에는 없다)."""

    @field_validator("stor_number", "estbl_year", mode="before")
    @classmethod
    def _lenient_int(cls, value: Any) -> Any:
        # 점포수·개설연도는 지자체가 직접 입력한 값이다. 비숫자 표기 하나 때문에 행
        # 전체가 검증 실패로 버려지지 않도록 None으로 두고 원문은 raw에 남긴다.
        return _lenient_int_value(value)

    @field_validator("latitude", "longitude", mode="before")
    @classmethod
    def _lenient_float(cls, value: Any) -> Any:
        # 좌표 결측·비숫자·비유한(NaN/inf) 표기는 None — 행은 주소로 살린다(원문은 raw).
        return _lenient_float_value(value)

    @field_validator("reference_date", mode="before")
    @classmethod
    def _lenient_date(cls, value: Any) -> Any:
        # 데이터기준일자가 ISO 형식이 아니어도 행을 버리지 않는다(원문은 raw).
        return _lenient_date_value(value)


class PublicCityPark(StandardItem):
    """전국도시공원정보표준데이터(15012890) 1행. 필드명은 공식 응답 명세 그대로다.

    ``manage_no``(관리번호, ``시군구코드-순번``)가 있지만 공개 파일에서 유일하지 않다 —
    2026-11-29 실측 18,376행 중 고유 16,996개(행정구역 통합으로 옛·새 제공기관이 같은 공원을
    함께 싣거나, 한 기관이 같은 번호를 여러 공원에 쓴다). 자연키 충돌 규칙은 소비자가 정한다.
    """

    manage_no: str | None = Field(default=None, alias="manageNo")
    park_nm: str | None = Field(default=None, alias="parkNm")
    park_se: str | None = Field(default=None, alias="parkSe")
    """공원구분(어린이공원·근린공원·소공원·문화공원·수변공원 …)."""
    rdnmadr: str | None = None
    lnmadr: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    park_ar: float | None = Field(default=None, alias="parkAr")
    """공원면적(㎡)."""
    mvm_fclty: str | None = Field(default=None, alias="mvmFclty")
    """공원보유시설(운동시설)."""
    amsmt_fclty: str | None = Field(default=None, alias="amsmtFclty")
    """공원보유시설(유희시설)."""
    cnvnnc_fclty: str | None = Field(default=None, alias="cnvnncFclty")
    """공원보유시설(편익시설)."""
    cltr_fclty: str | None = Field(default=None, alias="cltrFclty")
    """공원보유시설(교양시설)."""
    etc_fclty: str | None = Field(default=None, alias="etcFclty")
    """공원보유시설(기타시설)."""
    appn_ntfc_date: date | None = Field(default=None, alias="appnNtfcDate")
    """지정고시일."""
    institution_nm: str | None = Field(default=None, alias="institutionNm")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    instt_nm: str | None = None

    @field_validator("latitude", "longitude", "park_ar", mode="before")
    @classmethod
    def _lenient_float(cls, value: Any) -> Any:
        return _lenient_float_value(value)

    @field_validator("appn_ntfc_date", "reference_date", mode="before")
    @classmethod
    def _lenient_date(cls, value: Any) -> Any:
        return _lenient_date_value(value)


class PublicRuralExperienceVillage(StandardItem):
    """전국농어촌체험휴양마을표준데이터(15013113) 1행. 필드명은 공식 응답 명세 그대로다.

    관리번호 컬럼이 없고 ``instt_code``는 두 기관(한국농어촌공사·한국어촌어항공단)뿐이다 —
    호출자는 마을명과 시도·시군구로 자연키를 만든다. ``rprsntv_nm``(대표자명)은 개인 이름이다.
    """

    exprn_vilage_nm: str | None = Field(default=None, alias="exprnVilageNm")
    ctprvn_nm: str | None = Field(default=None, alias="ctprvnNm")
    signgu_nm: str | None = Field(default=None, alias="signguNm")
    exprn_se: str | None = Field(default=None, alias="exprnSe")
    """체험프로그램구분(``+`` 구분 원문)."""
    exprn_cn: str | None = Field(default=None, alias="exprnCn")
    """체험프로그램명(``+`` 구분 원문)."""
    hold_fclty: str | None = Field(default=None, alias="holdFclty")
    """보유시설정보."""
    exprn_ar: float | None = Field(default=None, alias="exprnAr")
    """체험휴양마을면적."""
    exprn_pic_url: str | None = Field(default=None, alias="exprnPicUrl")
    rdnmadr: str | None = None
    lnmadr: str | None = None
    rprsntv_nm: str | None = Field(default=None, alias="rprsntvNm")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    appn_date: date | None = Field(default=None, alias="appnDate")
    """지정일자."""
    homepage_url: str | None = Field(default=None, alias="homepageUrl")
    institution_nm: str | None = Field(default=None, alias="institutionNm")
    latitude: float | None = None
    longitude: float | None = None
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    instt_nm: str | None = None

    @field_validator("latitude", "longitude", "exprn_ar", mode="before")
    @classmethod
    def _lenient_float(cls, value: Any) -> Any:
        return _lenient_float_value(value)

    @field_validator("appn_date", "reference_date", mode="before")
    @classmethod
    def _lenient_date(cls, value: Any) -> Any:
        return _lenient_date_value(value)


class PublicRecreationForest(StandardItem):
    """전국휴양림표준데이터(15013111) 1행. 필드명은 공식 응답 명세 그대로다.

    2026-12-02 공개 파일 실측 186행. 관리번호 컬럼이 없다 — ``instt_code``는 제공기관(지자체)
    코드라 같은 기관의 휴양림 여러 곳이 공유한다(186행에 고유 120개, 한 코드가 최대 25행).
    호출자는 휴양림명과 시도명으로 자연키를 만든다. 휴양림명+시도명도 파일 안에서 유일하지
    않다(같은 이름·시도가 두 번 실린 행이 4쌍) — 중복 처리 규칙은 소비자가 정한다.

    면적(``rcrfrst_ar``)은 명세상 ㎡지만 단위가 섞여 있다 — 186행 중 19행이 1,000 미만
    (29·159·101.45 등, ha나 천㎡로 보인다)이라 값을 그대로 면적으로 비교하면 안 된다.
    전화번호 컬럼은 ``TELEPHONE_NUMBER``(휴양림전화번호)다 — 다른 표준데이터의
    ``PHONE_NUMBER``와 이름이 다르다.
    """

    rcrfrst_nm: str | None = Field(default=None, alias="rcrfrstNm")
    """휴양림명."""
    ctprvn_nm: str | None = Field(default=None, alias="ctprvnNm")
    """시도명."""
    rcrfrst_type: str | None = Field(default=None, alias="rcrfrstType")
    """휴양림구분(국유림·공유림·사유림)."""
    rcrfrst_ar: float | None = Field(default=None, alias="rcrfrstAr")
    """휴양림면적(명세 ㎡ — 단위가 섞여 있다, 클래스 설명)."""
    aceptnc_co: int | None = Field(default=None, alias="aceptncCo")
    """수용인원수."""
    admfee: str | None = None
    """입장료(자유 서술 원문 — ``+`` 구분, ``무료``·``0``·금액 표 등)."""
    stayng_posbl_yn: str | None = Field(default=None, alias="stayngPosblYn")
    """숙박가능여부(``Y``/``N``)."""
    main_fclty_nm: str | None = Field(default=None, alias="mainFcltyNm")
    """주요시설명(``+`` 구분 원문)."""
    rdnmadr: str | None = None
    """소재지도로명주소. 이 dataset에는 지번주소 컬럼이 없다."""
    institution_nm: str | None = Field(default=None, alias="institutionNm")
    """관리기관명."""
    telephone_number: str | None = Field(default=None, alias="telephoneNumber")
    """휴양림전화번호."""
    homepage_url: str | None = Field(default=None, alias="homepageUrl")
    latitude: float | None = None
    longitude: float | None = None
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    """제공기관코드 — 휴양림 식별자가 아니다(클래스 설명)."""
    instt_nm: str | None = None
    """제공기관명 — 공개 파일에만 있다."""

    @field_validator("aceptnc_co", mode="before")
    @classmethod
    def _lenient_int(cls, value: Any) -> Any:
        # 수용인원은 지자체 입력값이다 — 비숫자 표기 하나가 파일 전체를 거부하지 않게 None.
        return _lenient_int_value(value)

    @field_validator("latitude", "longitude", "rcrfrst_ar", mode="before")
    @classmethod
    def _lenient_float(cls, value: Any) -> Any:
        return _lenient_float_value(value)

    @field_validator("reference_date", mode="before")
    @classmethod
    def _lenient_date(cls, value: Any) -> Any:
        return _lenient_date_value(value)


class PublicCulturalFestival(StandardItem):
    fstvl_nm: str | None = Field(default=None, alias="fstvlNm")
    opar: str | None = None
    fstvl_start_date: date | None = Field(default=None, alias="fstvlStartDate")
    fstvl_end_date: date | None = Field(default=None, alias="fstvlEndDate")
    fstvl_co: str | None = Field(default=None, alias="fstvlCo")
    mnnst_nm: str | None = Field(default=None, alias="mnnstNm")
    auspc_instt_nm: str | None = Field(default=None, alias="auspcInsttNm")
    suprt_instt_nm: str | None = Field(default=None, alias="suprtInsttNm")
    phone_number: str | None = Field(default=None, alias="phoneNumber")
    homepage_url: str | None = Field(default=None, alias="homepageUrl")
    relate_info: str | None = Field(default=None, alias="relateInfo")
    rdnmadr: str | None = None
    lnmadr: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    reference_date: date | None = Field(default=None, alias="referenceDate")
    instt_code: str | None = None
    instt_nm: str | None = None


class PublicFileDataRecord(StandardItem):
    """data.go.kr 파일데이터 자동변환 API의 원본 row 보존 모델."""


class AgriWeatherObservationStation(StandardItem):
    no: int | None = Field(default=None, alias="No")
    obsr_spot_code: str | None = Field(default=None, alias="Obsr_Spot_Code")
    obsr_spot_nm: str | None = Field(default=None, alias="Obsr_Spot_Nm")
    do_se_code: str | None = Field(default=None, alias="Do_Se_Code")
    mgc_code: str | None = Field(default=None, alias="Mgc_Code")
    clmt_zone_code: str | None = Field(default=None, alias="Clmt_Zone_Code")
    comm_mthd_code: str | None = Field(default=None, alias="Comm_Mthd_Code")
    instl_la: float | None = Field(default=None, alias="Instl_La")
    instl_lo: float | None = Field(default=None, alias="Instl_Lo")
    instl_al: float | None = Field(default=None, alias="Instl_Al")
    instl_adres: str | None = Field(default=None, alias="Instl_Adres")
    obsr_begin_datetm: date | None = Field(default=None, alias="Obsr_Begin_Datetm")


class KwaterSluiceRecord(StandardItem):
    obsrdt: str | None = None
    lowlevel: float | None = None
    rf: float | None = None
    inflowqy: float | None = None
    totdcwtrqy: float | None = None
    rsvwtqy: float | None = None
    rsvwtrt: float | None = None
    damcode: str | None = None


class TagoBusTerminal(StandardItem):
    """TAGO 고속·시외버스 터미널 목록 항목."""

    terminal_id: str | None = Field(default=None, alias="terminalId")
    terminal_name: str | None = Field(default=None, alias="terminalNm")
    city_name: str | None = Field(default=None, alias="cityName")


class TagoBusCity(StandardItem):
    """TAGO 고속·시외버스 도시 코드 항목.

    원천 ``GetCtyCodeList`` 응답은 시기에 따라 ``cityCode``/``cityName`` 또는 소문자
    ``citycode``/``cityname`` 키를 반환하므로 둘 다 허용한다.
    """

    model_config = ConfigDict(coerce_numbers_to_str=True)
    city_code: str | None = Field(
        default=None,
        validation_alias=AliasChoices("cityCode", "citycode", "city_code"),
        serialization_alias="cityCode",
    )
    city_name: str | None = Field(
        default=None,
        validation_alias=AliasChoices("cityName", "cityname", "city_name"),
        serialization_alias="cityName",
    )


class TagoBusClass(StandardItem):
    """TAGO 고속·시외버스 등급 항목."""

    grade_id: str | None = Field(default=None, alias="gradeId")
    grade_name: str | None = Field(default=None, alias="gradeNm")


class TagoBusTimetable(StandardItem):
    """TAGO 출발·도착 터미널 기준 버스 배차 항목."""

    route_id: str | None = Field(default=None, alias="routeId")
    dep_place_name: str | None = Field(default=None, alias="depPlaceNm")
    arr_place_name: str | None = Field(default=None, alias="arrPlaceNm")
    dep_planned_time: str | None = Field(default=None, alias="depPlandTime")
    arr_planned_time: str | None = Field(default=None, alias="arrPlandTime")
    grade_name: str | None = Field(default=None, alias="gradeNm")
    adult_charge: int | None = Field(default=None, alias="charge")

    @field_validator("dep_planned_time", "arr_planned_time", mode="before")
    @classmethod
    def normalize_planned_time(cls, value: object) -> str | None:
        """TAGO가 숫자로도 반환하는 운행 시각을 문자열로 통일한다."""

        if value is None:
            return None
        return str(value)


class TagoTrainStation(StandardItem):
    """TAGO 도시별 일반철도 역. 좌표는 이 API에서 제공하지 않는다."""

    station_id: str | None = Field(default=None, alias="nodeid")
    station_name: str | None = Field(default=None, alias="nodename")


class TagoTrainCity(StandardItem):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    city_code: str | None = Field(default=None, alias="citycode")
    city_name: str | None = Field(default=None, alias="cityname")


class TagoTrainClass(StandardItem):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    grade_id: str | None = Field(default=None, alias="vehiclekndid")
    grade_name: str | None = Field(default=None, alias="vehiclekndnm")


class TagoTrainTimetable(StandardItem):
    """일반철도 예정 운행편. 지연·실시간 도착 또는 잔여 좌석이 아니다."""

    model_config = ConfigDict(coerce_numbers_to_str=True)
    train_number: str | None = Field(default=None, alias="trainno")
    grade_name: str | None = Field(default=None, alias="traingradename")
    dep_place_name: str | None = Field(default=None, alias="depplacename")
    arr_place_name: str | None = Field(default=None, alias="arrplacename")
    dep_planned_time: str | None = Field(default=None, alias="depplandtime")
    arr_planned_time: str | None = Field(default=None, alias="arrplandtime")
    adult_charge: int | None = Field(default=None, alias="adultcharge", ge=0)

    @field_validator("adult_charge", mode="before")
    @classmethod
    def reject_boolean_fare(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("adultcharge must be a non-negative amount, not a boolean")
        return value


class ParkingFacility(StandardItem):
    """한국교통안전공단 주차장 시설정보. 관리 ID는 확장 ID까지 보존한다."""

    prk_center_id: str
    prk_plce_nm: str | None = None
    prk_plce_adres: str | None = None
    prk_plce_entrc_la: float | None = None
    prk_plce_entrc_lo: float | None = None
    prk_cmprt_co: int | None = Field(default=None, ge=0)
    prk_plce_adres_sido: str | None = None
    prk_plce_adres_sigungu: str | None = None
    parkng_chrge_se: str | None = None
    parkng_chrge_se_nm: str | None = None
    prk_manage_agent: str | None = None
    prk_manage_agent_nm: str | None = None


class ParkingOperation(StandardItem):
    """요일별 시각과 요금 묶음은 원천의 중첩 구조를 유지한다."""

    prk_center_id: str
    opertn_bs_free_time: int | None = Field(default=None, ge=0)
    sunday: dict[str, Any] | None = Field(default=None, alias="Sunday")
    monday: dict[str, Any] | None = Field(default=None, alias="Monday")
    tuesday: dict[str, Any] | None = Field(default=None, alias="Tuesday")
    wednesday: dict[str, Any] | None = Field(default=None, alias="Wednesday")
    thursday: dict[str, Any] | None = Field(default=None, alias="Thursday")
    friday: dict[str, Any] | None = Field(default=None, alias="Friday")
    saturday: dict[str, Any] | None = Field(default=None, alias="Saturday")
    holiday: dict[str, Any] | None = Field(default=None, alias="Holiday")
    basic_info: dict[str, Any] | None = None
    fxamt_info: dict[str, Any] | None = None


class ParkingRealtime(StandardItem):
    prk_center_id: str
    pkfc_parking_lots_total: int = Field(alias="pkfc_ParkingLots_total", ge=0)
    pkfc_available_parking_lots_total: int = Field(alias="pkfc_Available_ParkingLots_total", ge=0)

    @field_validator("pkfc_parking_lots_total", "pkfc_available_parking_lots_total", mode="before")
    @classmethod
    def _validate_count(cls, value: Any) -> int:
        if not isinstance(value, (str, int)) or not _INT_TEXT_RE.fullmatch(str(value).strip()):
            raise ValueError("invalid parking count")
        return int(value)
