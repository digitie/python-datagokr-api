# python-datagokr-api

![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)
![MIT 라이선스](https://img.shields.io/badge/License-MIT-blue.svg)
![Ruff](https://img.shields.io/badge/code%20style-ruff-000000.svg)

`python-datagokr-api`(Python import 패키지 `datagokr`)는 TripMate가 쓰는 공공데이터포털
(data.go.kr) 표준데이터 Open API, 파일데이터 자동변환 API, 개별 OpenAPI 일부를 감싸는 작은
typed Python client 라이브러리입니다. `DataGoKrClient`는 async 전용 인터페이스로 서비스별
속성(`museum_art`, `parking`, `parking_info`, `tourist_attraction`, `festival`, `special_street`,
`traditional_market`, `city_park`, `rural_experience_village`, `recreation_forest`, `file_data`, `agri_weather`, `kwater_sluice`, `express_bus`, `intercity_bus`, `train`)을 제공하며, 모든 응답을 Pydantic v2 모델로
typed 변환합니다.

최근 변경 사항은 [`CHANGELOG.md`](CHANGELOG.md)의 `[Unreleased]`를 참고합니다.

## 제공 표면

| 표면 | 진입점 | 설명 |
|------|--------|------|
| 표준데이터 9종 | `client.museum_art` / `client.parking` / `client.tourist_attraction` / `client.festival` / `client.special_street` / `client.traditional_market` / `client.city_park` / `client.rural_experience_village` / `client.recreation_forest` | 박물관미술관·주차장·관광지·문화축제·지역특화거리·전통시장·도시공원·농어촌체험휴양마을·휴양림 표준데이터 Open API(축제 외 8종은 포털 공개 파일도) |
| 파일데이터 자동변환 9종 | `client.file_data` | 서울 책방, 경기 무슬림 친화 음식점, 안산 세계맛집, 제주 향토음식점 및 교통·지도 5종(공개 CSV 포함) |
| 주차정보 | `client.parking_info` | 한국교통안전공단 시설·운영·실시간 주차정보 |
| 개별 OpenAPI 2종 | `client.agri_weather` / `client.kwater_sluice` | 농업기상 관측지점 상세정보, 한국수자원공사 수문 운영 정보 |
| TAGO 버스 2종 | `client.express_bus` / `client.intercity_bus` | 고속·시외버스 터미널·도시·등급 및 출발/도착지 기준 운행정보 |
| TAGO 열차 | `client.train` | 도시·차량종류·도시별 철도역 및 출발/도착 역 기준 예정 운행편 |
| 파일 저장 helper | `client.save_to_local()` / `client.save_to_rustfs()` | 다운로드한 바이트를 로컬/RustFS 객체 저장소에 저장 |

## 먼저 읽을 문서

README는 입구 역할만 합니다. 세부 규칙과 결정은 아래 문서를 정본으로 봅니다.

| 필요 정보 | 문서 |
|-----------|------|
| 에이전트 작업 규칙과 도메인 어휘 | [`SKILL.md`](SKILL.md) |
| 설계 결정 | [`docs/decisions.md`](docs/decisions.md) |
| 변경 이력 | [`CHANGELOG.md`](CHANGELOG.md) |

## 설치

개발 중인 저장소는 편집 가능 모드로 설치합니다.

```bash
pip install -e ".[dev]"
```

PyPI 공개 배포는 하지 않습니다. TripMate 등 내부 소비자는 GitHub 저장소를 직접
의존성으로 설치합니다.

```bash
pip install "python-datagokr-api @ git+https://github.com/digitie/python-datagokr-api.git"
```

## 사용법

```python
from datagokr import DataGoKrClient

async with DataGoKrClient(max_rps=5) as client:
    page = await client.museum_art.list(num_of_rows=10)
    print(page.total_count, page.items[0].fclty_nm)

    file_page = await client.file_data.ansan_world_restaurants(per_page=10)
    print(file_page.items[0].raw["가게명"])

    timetable = await client.express_bus.timetable_list(
        departure_terminal_id="NAEK010",
        arrival_terminal_id="NAEK020",
        departure_date="20260925",
    )
    print(timetable.items[0].dep_planned_time, timetable.items[0].adult_charge)
```

`client.express_bus`와 `client.intercity_bus`는 각각 `terminal_list()`, `city_list()`,
`class_list()`, `timetable_list()`를 제공한다. `terminal_list()`는 paging을 지원하며
`iter_terminals()`로 전체 기준정보를 순회할 수 있다. 도시·등급 목록은 제공기관이 paging
파라미터 없이 한 번에 제공하므로 한 요청으로 끝낸다. `timetable_list()`의 출발일은 `date`
또는 `YYYYMMDD` 문자열로 전달한다. 시외버스 운행정보는 제공기관의 현재 정책상
`Asia/Seoul` 기준 당일 배차만 제공하므로, 다른 날짜는 원격 호출 전에 `ValueError`로 거부한다.

인증키는 `DataGoKrClient(api_key="...")`로 직접 넘기거나 `DATA_GO_KR_SERVICE_KEY`
환경변수에 설정합니다. data.go.kr 엔드포인트 서비스키 환경변수는 형제 저장소와
이 이름으로 통일합니다(`docs/decisions.md` D-002). `.env`는 저장소에 포함하지 않습니다.

### 교통·지도 파일과 주차정보

공개 CSV는 아래 다섯 자료에서 서비스키 없이 쓸 수 있다. 표의 파일 기준일과 행 수는
2026-12-20 포털 상세 화면과 실제 내려받은 파일을 대조한 값이다. 각 항목의
`public_data_detail_pk`는 해당 판의 odcloud 명세에서도 확인했다.

| 자료 | `dataset` | 파일 기준일 | 행 수 | 주요 열 |
|---|---|---|---:|---|
| [주차장시설정보](https://www.data.go.kr/data/15134478/fileData.do) | `datagokr_parking_facilities` | 2023-05-10 | 222,709 | 주차장 관리번호, 주차장명, 주차장 주소, 주차장 입구위치 위도·경도, 주차장의 총 주차구획 수 |
| [강문화관](https://www.data.go.kr/data/15006197/fileData.do) | `datagokr_river_museums` | 2024-09-13 | 5 | 구간명, 문화관명, 주소, 전화번호, 운영시간, 주요시설 |
| [으뜸촌](https://www.data.go.kr/data/15117119/fileData.do) | `datagokr_eutteum_villages` | 2025-12-31 | 66 | 시도, 시군, 마을명, 심사연도, 체험, 교육, 음식, 숙박, 주소 |
| [농어촌체험휴양마을](https://www.data.go.kr/data/15132811/fileData.do) | `datagokr_rural_villages` | 2023-05-12 | 1,099 | 시도명, 시군구명, 체험마을명, 체험프로그램명, 소재지도로명주소, 위도, 경도 |
| [찾아가는양조장](https://www.data.go.kr/data/15048756/fileData.do) | `datagokr_visiting_breweries` | 2026-07-31 | 64 | 상호명, 주소, 주종, 홈페이지, 양조장상시방문가능여부, 양조장예약방문가능여부, 양조장선정유효기간년도 |

```python
async with DataGoKrClient(timeout=60, max_rps=1) as client:
    async for row in client.file_data.iter_file_all("datagokr_river_museums"):
        print(row.raw["문화관명"], row.raw["주소"])
```

기본 전송기는 압축 해제 후 메타데이터 256 KiB, 주차장 48 MiB, 농어촌체험휴양마을 4 MiB,
나머지 공개 CSV 각각 1 MiB를 넘으면 연결을 닫고 `ResponseParseError`를 낸다.
사용자가 제공한 바이트 반환 전송기는 반환 직후 크기를 검사한다. 공개 CSV는 임시 파일에 저장하고
검증과 순회 중 128행마다 취소를 확인한다. 중도 종료 시 `contextlib.aclosing`으로 순회자를 닫으면
임시 파일도 즉시 닫힌다.

CSV는 열 이름 양끝 공백만 제거하고 빈 문자열을 포함해 원문 값을 보존한다.
마을 파일의 좌표 열에는 실제로 공백이 있다. 주차장 파일은 약 26 MB이며
전체 파일을 검증한 뒤 한 행씩 반환한다. 등록 판이나 필수 열, 행 너비, 행 수가
다르면 `ResponseParseError`로 중단한다. 포털 판이 바뀌면 카탈로그를 다시 확인한다.
odcloud 승인 키가 있으면 `await client.file_data.list(dataset, page_no=1, per_page=10)`
또는 `await client.file_data.river_museums(per_page=10)`처럼 접두어를 뺀 이름으로 조회한다.

[한국교통안전공단 주차정보 제공 API](https://www.data.go.kr/data/15099883/openapi.do)는
`DATA_GO_KR_SERVICE_KEY`가 필요하다. 상세 화면에 첨부된
[기술문서](https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_000000007705370&fileDetailSn=1)의
`Parking_v1` 계약을 사용한다. 세 메서드 모두 시도 2자리, 시군구 5자리 필터를 생략할 수 있다.

```python
async with DataGoKrClient(max_rps=1) as client:
    facilities = await client.parking_info.facilities(page_no=1, num_of_rows=100)
    operations = await client.parking_info.operations(sido_cd="11")
    page = await client.parking_info.realtime(sido_cd="11", sigungu_cd="11110")
    for item in page.items:
        print(item.prk_center_id, item.pkfc_available_parking_lots_total)
```

페이지는 `total_count`, `total_pages`, `items`를 제공한다. 시설·운영·실시간은
각각 `PrkSttusInfo_v1`, `PrkOprInfo_v1`, `PrkRealtimeInfo_v1`을 `format=2`로
호출한다. 행 순서 대신 확장 ID를 포함한 `prk_center_id`로 연결한다. 운영시간과
요금은 `item.sunday`, `item.basic_info`, `item.fxamt_info` 등 중첩 구조로 보존한다.
실시간 원문 `pkfc_ParkingLots_total`과 `pkfc_Available_ParkingLots_total`은
각각 총 구획 수와 주차 가능 구획 수다. 0도 유효하며 명세에 관측 시각은 없다.
모든 원문은 `item.raw`에서 확인할 수 있다.

#### 검증 결과와 결합 시 주의점

2026-12-20 공개 CSV 5종의 전량 순회가 통과했다. 서비스키를 넣은 실서버 요청은
주차정보 세 기능에서 각각 HTTP 403, odcloud 다섯 자료에서 각각 HTTP 401을 받았다.
인증 성공 응답은 확인하지 못했다. 주차 기술문서의 JSON 예제는 세 기능별 2행씩
모의 전송해 원문 보존을 확인했다. odcloud는 자료별 명세
(`https://infuser.odcloud.kr/oas/docs?namespace={자료번호}/v1`)와 모의 응답으로 검증했다.

- 같은 날 [전국주차장](https://www.data.go.kr/data/15012896/standard.do) 19,699행과 비교했다.
  15134478의 관리번호는 `prkplce_no`와 일치하는 값이 없었다. 주차장명 공란은
  130,900행이고, 이름과 주소(도로명 또는 지번)가 모두 일치한 행은 199개였다.
- [전국농어촌체험휴양마을](https://www.data.go.kr/data/15013113/standard.do) 1,261행과
  시도·시군구·마을명의 양끝 공백만 제거해 대조했다. 양쪽에서 유일하고 일치한 행은
  으뜸촌 32개, 보강 파일 535개였다. 미일치만으로 으뜸촌 여부를 확정할 수 없다.
  기존 표준데이터 호출은 `client.rural_experience_village.iter_file_all()`이다.

### 일반철도 예정 운행정보

[국토교통부 TAGO 열차정보 15098552](https://www.data.go.kr/data/15098552/openapi.do)의
네 오퍼레이션을 `client.train.city_list()`, `class_list()`,
`station_list(city_code="11")`, `timetable_list()`로 제공한다. 도시·차량종류는 한 번,
역 목록은 `iter_stations(city_code="11", max_pages=...)`로 제한해 조회할 수 있다.

```python
async with DataGoKrClient(max_rps=1) as client:
    page = await client.train.timetable_list(
        departure_station_id="NAT010000",
        arrival_station_id="NAT014445",
        departure_date="20260927",
        train_grade_code="00",
    )
    for trip in page.items:
        print(trip.train_number, trip.dep_planned_time, trip.arr_planned_time)
```

날짜 없는 시각으로 축약하지 않고 다음날 도착도 원문 날짜와 함께 보존한다. 역 목록에는
좌표가 없고 시간표에는 실시간 지연·잔여 좌석이 없다. 버스와 동일한 인증키를 사용해도
열차 서비스 활용신청 권한은 별도다. 2026-09-27 배포 환경의 한 차례 진단은 HTTP 403으로
실패했으며 원인을 권한 미승인으로 단정하지 않는다. 실제 승인 확인 전 반복 호출하지 않는다.
따라서 현재 검증은 공식 명세 기반 오프라인 계약 테스트이며 live 성공을 주장하지 않는다.

도시/역/차량종류를 캐시하고 시간표는 필요한 출발·도착 역과 날짜에 한해 조회한다.
공식 포털의 개발계정 트래픽 표시는 2026-09-27 확인 시 10,000건이며, 실제 할당량·운영계정
조건은 사용자의 승인 내역을 따른다. 초당 제한과 일일 할당량은 별개다. 공용 클라이언트의
TPS를 사용하고 `iter_stations`에는 `max_pages`를 지정한다.

TAGO 열차·버스는 명시적인 결과 코드와 응답 구조를 검사한다. 정상 빈 `item`은 빈 목록,
결과 코드 누락·잘못된 행 타입·모순된 총건수는 `datagokr.exceptions.ResponseParseError`로
구분한다. 403·인증 오류를 운행편 없음으로 처리하지 않는다. 잘못된 음수·bool 운임은
모델 검증 오류이며 정상 0원은 그대로 보존한다.

## 원천 형식 변경 감지

모델 필드는 모두 `None` 기본값이라, 원천이 필드 이름을 바꾸면 옛 이름만 읽는 파서는 오류 없이
모든 행을 `None`으로 채운다(2026-09 휴게소 표준데이터 사고). 그래서 응답 페이지마다 **키 부재와
값 비어 있음을 구분**한다. 페이지 행이 1개 이상인데 어떤 모델 필드의 alias(alias와 필드명)가
**모든 행에서** 키로 없으면 `datagokr.SchemaDriftError`(`ResponseParseError` 하위)를 낸다.
값이 빈 키(`""`·null), 일부 행에만 없는 희소 필드, 처음 보는 새 키는 실패 사유가 아니다.
오류의 `endpoint`·`missing`·`unknown_keys`(사라진 이름과 닮은 키 먼저, 최대 10개)는 키
이름만 담고 값은 담지 않는다. 원천 명세상 통째로 없을 수 있는 필드는 service가 이유와 함께
명시적으로 뺀다(전통시장·특화거리 Open API의 `instt_nm`·`instt_code`, 고속버스 터미널의 `city_name`,
수문 정보의 `damcode`). 기본은 실패이고, 꼭 필요하면
`DataGoKrClient(schema_drift="warn")`으로 `SchemaDriftWarning`만 내고 계속할 수 있다.

행이 1개뿐인 페이지에서 "모든 행에 없다"는 "이 행에 없다"와 같으므로, 표를 식별 키(id·이름·운행
시각 — 행 수와 무관하게 항상 검사)와 값 키(요금·등급·주소 등 — 페이지 행이 3개 이상일 때만 검사)로
나눈다. 형식 변경은 `warnings`(기본 필터는 같은 위치 경고를 한 번만 보여 준다)와 별도로
`logging.getLogger("datagokr")`에 매번 WARNING으로 남는다.

실제 응답으로 확인한 표(포털 공개 파일 8종·TAGO 12종, `tests/data/live_2026-12-02/`)만 검증된
표다. 운영 키가 403이라 실제 응답을 보지 못한 표(표준데이터 Open API 9종 — 도시공원·휴양림 포함 —,
농업기상, 수문)는 `verified=False`이고, 키가 사라져도 모드와 무관하게 경고만 낸다(오류 메시지에
`[unverified table]`). 승인된 키로 표본을 떠서 검증으로 올리는 절차는
`src/datagokr/_schema_drift.py` 모듈 문서에 있다.

같은 경로에서 응답 구조 이상도 빈 결과로 삼키지 않는다. Open API 페이지의 모든 행이 모델 검증에
실패하거나(행 3개 이상 페이지 — 행 1~2개는 기형 행으로 건너뛴다), 선언 건수(`totalCount`)로는 행이 있어야 하는 페이지에 항목이 없으면
`ResponseParseError`다. 파일데이터 자동변환(`file_data`)은 원본 row를 그대로 돌려주는 raw
경로라 검사하지 않는다.

## 비동기 전환과 TPS 설정

모든 API 조회, `debug_fetch()`, 파일 저장은 `await`로 호출한다. 페이지와 항목은
`async for page in client.museum_art.iter_pages()` 및
`async for item in client.museum_art.iter_all()`로 순회한다. `close()`와 동기 context
manager는 제거했다. `async with` 또는 `await client.aclose()`로 연결을 해제한다.
위 예제는 async 함수 내부에서 실행하며, 일반 스크립트는 가장 바깥에서 한 번
`asyncio.run(main())`을 호출한다.

`max_rps`는 초당 충전량이고 기본값은 5다. 초기 burst 용량은 `max(1, max_rps)`다.
`AsyncTokenBucket(max_rps=0.5, capacity=1)`처럼 1 TPS 미만도 지원한다.
여러 클라이언트가 같은 quota를 쓰면 `rate_limiter=bucket`으로 같은 버킷을 주입한다.
주입한 버킷이 `max_rps`보다 우선하며 한 이벤트 루프에서만 공유할 수 있다.
서비스별 요청, 재시도, redirect가 모두 같은 예산을 소비한다.
자세한 계약과 검증 범위는 [비동기·TPS 안내](docs/async-tps.md)를 참고한다.

## RustFS 저장 설정 (선택)

`client.save_to_rustfs()`(`src/datagokr/storage.py`)로 다운로드한 바이트를 로컬 저장과
동시에 S3 호환 RustFS 객체 저장소에 올리려면 아래 환경변수를 설정합니다. `await save_to_local()`만
쓰는 경우에는 필요 없습니다.

각 값은 `save_to_rustfs()` 호출 시 넘긴 인자(또는 `DataGoKrClient` 생성 시 넘긴 값) →
`DATAGOKR_RUSTFS_*` 환경변수 → `RUSTFS_*` 환경변수 → 기본값 순으로 해석됩니다(먼저
찾은 값을 사용).

| 환경변수 (`DATAGOKR_` 접두 우선, 없으면 `RUSTFS_` 접두 사용) | 역할 | 기본값 |
|------|------|--------|
| `DATAGOKR_RUSTFS_BUCKET` / `RUSTFS_BUCKET` | 업로드 대상 버킷명 | `datagokr-uploads` |
| `DATAGOKR_RUSTFS_ENDPOINT_URL` / `RUSTFS_ENDPOINT_URL` | RustFS S3 호환 엔드포인트 URL | 없음(미설정 시 boto3 기본 리졸버 사용) |
| `DATAGOKR_RUSTFS_ACCESS_KEY_ID` / `RUSTFS_ACCESS_KEY_ID` | 액세스 키 ID | 없음 |
| `DATAGOKR_RUSTFS_SECRET_ACCESS_KEY` / `RUSTFS_SECRET_ACCESS_KEY` | 시크릿 액세스 키 | 없음 |
| `DATAGOKR_RUSTFS_REGION_NAME` / `RUSTFS_REGION_NAME` | 리전명 | `us-east-1` |

RustFS 업로드에는 `boto3`가 필요합니다(`pip install boto3`, 패키지 자체 의존성에는
포함되어 있지 않습니다). 액세스 키/시크릿 키를 모두 설정하지 않으면 boto3 기본 자격
증명 체인(환경변수, 공유 credentials 파일 등)을 그대로 따릅니다. `.env`는 저장소에
포함하지 않습니다.

## 예제: 관광지 표준데이터 조회

```python
from datagokr import DataGoKrClient

async with DataGoKrClient(max_rps=5) as client:
    page = await client.tourist_attraction.list(num_of_rows=5)
    for item in page.items:
        print(item.trrsrt_nm, item.rdnmadr)
```

이 예제는 표준데이터 표면 1종만 다루며, 파일데이터·개별 OpenAPI 호출 방식은 위 "사용법"과
`SKILL.md`를 참고합니다.

## 검증

```bash
python -m pytest -q -m "not live"
python -m ruff check .
python -m mypy src/datagokr
```

공개 CSV는 `python -m pytest -m live tests/integration/test_live_file_data.py -k public_csv`로 키 없이 검증한다.
인증이 필요한 live 테스트는 `DATA_GO_KR_SERVICE_KEY`가 있을 때만
`python -m pytest -m live`로 별도 실행합니다.

## 데이터 출처

현재 포함한 표준데이터셋은 아래 아홉 가지입니다.

- 전국박물관미술관정보표준데이터: `tn_pubr_public_museum_artgr_info_api`
- 전국주차장정보표준데이터: `tn_pubr_prkplce_info_api`
- 전국관광지정보표준데이터: `tn_pubr_public_trrsrt_api`
- 전국문화축제표준데이터: `tn_pubr_public_cltur_fstvl_api`
- 전국지역특화거리표준데이터: `tn_pubr_public_area_spcliz_stret_api`
- 전국전통시장표준데이터: `tn_pubr_public_trdit_mrkt_api` (공공데이터포털 15012894,
  소상공인시장진흥공단, 연간 갱신. 서비스키마다 이 API를 따로 활용신청해야 하며,
  신청하지 않은 키는 HTTP 403 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`를 받는다)
- 전국도시공원정보표준데이터: `tn_pubr_public_cty_park_info_api` (공공데이터포털 15012890, 연간 갱신)
- 전국농어촌체험휴양마을표준데이터: `tn_pubr_public_frhl_exprn_vilage_api` (공공데이터포털 15013113,
  반기 갱신)
- 전국휴양림표준데이터: `tn_pubr_public_rcrfrst_api` (공공데이터포털 15013111. 2026-12-02 운영 키 두
  개가 모두 HTTP 403 — 공개 파일을 쓴다)

전통시장·지역특화거리는 `iter_file_pages()`/`iter_file_all()`로 포털 공개 파일(15012894·15017322)을
**서비스키 없이** 전량 받을 수 있다(2026-11-09 실측 1,393행·274행). 파일은 은퇴까지 결정하는 전체
snapshot이므로 짧거나 기형인 파일은 성공으로 내지 않고 `ApiErrorResponse`(`FILE_*`)로 거부한다.

주차장(15012896)·박물관미술관(15017323)·관광지(15021141)도 같은 `iter_file_pages()`/`iter_file_all()`을
가진다(2026-11-10 실측 18,994행·1,070행·897행 — 운영 키가 Open API에서 403을 받던 dataset이다).
주차장 파일에는 `PRKPLCE_NO`가 같은 행이 여럿 있다(18,994행 중 고유 17,878개) — 자연키 충돌
규칙은 소비자가 정한다.

도시공원(15012890)·농어촌체험휴양마을(15013113)도 같은 `iter_file_pages()`/`iter_file_all()`을 가진다
(2026-11-29 실측 18,376행·1,261행). 도시공원의 `MANAGE_NO`(관리번호)는 유일하지 않고(고유 16,996개),
농어촌체험휴양마을에는 관리번호가 없다(마을명·시도·시군구로 자연키를 만든다). 두 Open API 경로의
camelCase 응답 필드명은 다른 표준데이터의 명명 규칙을 따른 것이고 운영 키로는 확인하지 못했다
(파일 경로는 실측). 관광지·도시공원·체험마을의 면적·수용인원·날짜·좌표 자유 표기는 행을 버리지 않고
None으로 둔다(원문은 `raw`).

휴양림(15013111)도 같은 `iter_file_pages()`/`iter_file_all()`을 가진다(2026-12-02 실측 186행, 테이블
`tn_pubr_public_rcrfrst_svc`). 컬럼은 `RCRFRST_NM`·`CTPRVN_NM`·`RCRFRST_TYPE`·`RCRFRST_AR`·
`ACEPTNC_CO`·`ADMFEE`·`STAYNG_POSBL_YN`·`MAIN_FCLTY_NM`·`RDNMADR`·`INSTITUTION_NM`·`TELEPHONE_NUMBER`·
`HOMEPAGE_URL`·`LATITUDE`·`LONGITUDE`·`REFERENCE_DATE`(+ 행에만 `INSTT_CODE`·`INSTT_NM`)다 — 전화는
다른 표준데이터의 `PHONE_NUMBER`가 아니라 `TELEPHONE_NUMBER`이고, 지번주소 컬럼은 없다. 관리번호가
없고 `INSTT_CODE`는 제공기관 코드라 휴양림 여러 곳이 공유한다(고유 120개) — 휴양림명·시도로 자연키를
만든다(그것도 4쌍이 겹친다). `RCRFRST_AR`(명세 ㎡)은 단위가 섞여 19행이 1,000 미만이다. 형식 변경 검사의 식별 키는 휴양림명·시도명이고,
`INSTT_CODE`·`INSTT_NM`·`INSTITUTION_NM`·`RCRFRST_AR`은 이름이 바뀌어도 파일을 거부하지 않는다
(`StandardFileSpec.optional_fields`).

전국체육시설표준데이터(15096288)는 포털 공개 파일이 없다 — 파일 헤더가 `totalCount` 0·컬럼 1개를
돌려주고 상세 화면의 제공형태가 REST(국민체육진흥공단 OpenAPI, 실시간)뿐이다(2026-11-29 확인).

TripMate/`kor-travel-map`(구 `python-krtour-map`) 큐레이션 후보로 쓰는 data.go.kr
파일데이터 자동변환 API도 raw row 보존 형태로 포함합니다.

- 서울특별시_책방(서점) 현황정보: `datagokr_seoul_bookstores`
- 경기관광공사_경기도 무슬림 친화 음식점: `datagokr_gyeonggi_muslim_friendly_restaurants`
- 경기도 안산시_세계맛집(안산맛집): `datagokr_ansan_world_restaurants`
- 제주특별자치도_향토음식점지정현황: `datagokr_jeju_local_restaurants`

TripMate 문서에서 별도 `python-*-api` 소유가 없는 data.go.kr OpenAPI도 함께 둡니다.

- 농촌진흥청 국립농업과학원 농업기상 관측지점 상세정보: `1390802/AgriWeather/getObsrSpotList`
- 한국수자원공사 수문 운영 정보: `B500001/dam/sluicePresentCondition/*`
- 국토교통부 TAGO 고속버스정보: `1613000/ExpBusInfo/*` (데이터셋 `15098522`)
- 국토교통부 TAGO 시외버스정보: `1613000/SuburbsBusInfo/*` (데이터셋 `15098541`)

## 디렉터리 개요

| 경로 | 역할 |
|------|------|
| `src/datagokr/client.py` | `DataGoKrClient` 진입점과 서비스 속성 조립 |
| `src/datagokr/config.py` | 환경변수·인증키·RustFS 설정 로딩 |
| `src/datagokr/services/standard.py` | 표준데이터 9종 서비스 |
| `src/datagokr/services/file_data.py` | 파일데이터 자동변환 카탈로그와 공개 CSV |
| `src/datagokr/services/parking_info.py` | 한국교통안전공단 주차정보 |
| `src/datagokr/services/openapi.py` | 개별 OpenAPI(농업기상, 수문, TAGO 버스) 서비스 |
| `src/datagokr/models.py` | Pydantic v2 응답 모델 |
| `src/datagokr/transport.py` | httpx 기반 비동기 전송 계층 |
| `src/datagokr/storage.py` | 로컬/RustFS 저장 helper |
| `tests/unit/` | 네트워크 호출 없는 단위 테스트 |
| `tests/integration/` | `@pytest.mark.live`가 붙은 실제 data.go.kr 호출 테스트 |

## 문서와 기여 규칙

- 모든 Markdown 문서는 한글로 작성합니다. 코드 식별자, 명령어, URL, provider 원문 용어만
  예외로 원문을 유지합니다.
- 작업 전 [`AGENTS.md`](AGENTS.md)와 [`SKILL.md`](SKILL.md)를 확인합니다.
- 주요 구조 결정은 [`docs/decisions.md`](docs/decisions.md)에 ADR로 남기고, 사용자 가시
  변경은 [`CHANGELOG.md`](CHANGELOG.md)에 기록합니다.
- `main` 직접 push 대신 작업 브랜치와 PR을 사용합니다.

## 법적 고지

이 저장소의 라이선스(MIT, [`LICENSE`](LICENSE))는 이 저장소의 코드에만 적용됩니다.
공공데이터포털(data.go.kr), 농촌진흥청, 한국수자원공사, 서울특별시·경기관광공사·안산시·
제주특별자치도 등 원 제공기관의 데이터/API 이용은 각 제공기관의 이용약관과 재배포 조건을
따라야 하며, 이 저장소가 그 준수나 데이터의 정확성·최신성을 보장하지 않습니다.
