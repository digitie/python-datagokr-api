# Changelog

이 프로젝트의 주목할 만한 변경 사항을 이 파일에 기록합니다.

형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를 따르고, 이
프로젝트는 [Semantic Versioning](https://semver.org/lang/ko/)을 따릅니다.

## [Unreleased]

- Python 기준을 3.12로 올렸다(`requires-python >=3.12`). 쓰는 앱이 모두 3.12다. CI도 3.12 하나로 돌린다. 공개 API와 해석 결과는 그대로다.

### Fixed

- 전국주차장 표준데이터의 `insttCode`·`insttNm`을 `instt_code`·`instt_nm`으로 읽도록 복원했다.

- 공개 CSV와 메타데이터의 압축 해제 후 크기를 제한하고 임시 파일에서 검증한다. 검증과 순회 모두 128행마다 취소를 확인한다.
- 주차 오류에는 알려진 코드 또는 `UNKNOWN`과 고정 문구만 표시한다. 응답의 페이지 크기와 전체 건수로 계산한 행 수가 다르면 `ResponseParseError`로 거부한다.

### Added

- `client.file_data.iter_file_all(dataset)`으로 주차장시설정보·강문화관·으뜸촌·농어촌체험휴양마을·
  찾아가는양조장 CSV를 키 없이 검증하고 읽는다. 같은 다섯 자료의 odcloud 조회도 추가했다.
- `client.parking_info`에 한국교통안전공단 주차장 시설·운영·실시간 정보와 지역 필터를 추가했다.
  공개 CSV 전량 검증 결과와 인증 요청의 HTTP 401·403 제약은 [사용법](README.md)에 기록했다.

- `DataGoKrClient(http_transport=...)`(`AsyncHttpxTransport`에도 같은 인자): 모든 HTTP 호출(서비스키
  Open API·공개 파일 다운로드, redirect 후속 요청 포함)이 지나갈 httpx `AsyncBaseTransport`를 주입한다 —
  호출 로그 래퍼 같은 관측 계층용. timeout·redirect 설정은 라이브러리 것을 그대로 쓰고, 주입 transport는
  **빌려 쓴다**(`aclose()`가 닫지 않는다, 수명은 호출자 몫). 생략하면 종전과 같다.
- `DataGoKrClient.recreation_forest`(전국휴양림표준데이터 15013111, `PublicRecreationForest`,
  `RecreationForestService`, `RECREATION_FOREST_FILE`). Open API(`tn_pubr_public_rcrfrst_api`)는
  운영 키 두 개가 모두 403이라 포털 공개 파일(`iter_file_pages()/iter_file_all()`, 서비스키 없음)을
  쓴다. 2026-12-02 실측 186행 — 컬럼표를 실측으로 검증(`verified=True`)하고 3행을
  `tests/data/live_2026-12-02/`에 둔다. 전화는 `TELEPHONE_NUMBER`, 주요시설은 `MAIN_FCLTY_NM`,
  면적은 `RCRFRST_AR`(단위 혼재)다. 수용인원·면적·날짜 자유 표기는 행을 버리지 않고 None(원문은
  `raw`). 식별 키는 휴양림명·시도명(행 1개 페이지에서도 검사). 행에만 실리는 `INSTT_CODE`·`INSTT_NM`과
  관리기관명·면적은 형식 변경 검사에서 뺀다(`StandardFileSpec.optional_fields`) — 이름이 바뀌어도 수집을 멈추지 않는다.
- **원천 형식 변경 감지**: 표준데이터 Open API·포털 공개 파일·TAGO·농업기상·수문 응답마다
  모델 필드의 키가 페이지 행 **전체에서** 사라졌는지 본다. 사라졌으면
  `SchemaDriftError`(`ResponseParseError` 하위, `endpoint`·`missing`·`unknown_keys`, 값은 싣지
  않음)를 낸다. 값이 빈 키·희소 필드·새 키는 정상이다. 기본은 실패이고
  `DataGoKrClient(schema_drift="warn")`(각 service 생성자에도 같은 인자)으로 경고만 낼 수 있다.
  실제 응답으로 확인하지 못한 표(표준데이터 Open API 9종·농업기상·수문, 운영 키 403)는
  미검증(`verified=False`)이라 모드와 무관하게 경고만 낸다. 검증 승격 절차는
  `datagokr/_schema_drift.py` 모듈 문서. 식별 키(id·이름·운행 시각)는 항상, 값 키(요금·등급·
  주소 등)는 페이지 행이 3개 이상일 때만 검사한다. 형식 변경은 `datagokr` logger에도 매번
  WARNING으로 남는다.
  2026-12-02 실제 응답(공개 파일 8종·TAGO 12종)을 `tests/data/live_2026-12-02/`에 오프라인
  표본으로 둔다.

### Fixed

- 표준데이터 Open API가 대문자 snake 키(`MANAGE_NO`)를 보내면 필드명으로 맞춰 읽는다 —
  도시공원 Open API 출력결과 명세가 이 형식이라, 예전에는 모든 필드가 `None`이 될 수 있었다.
- Open API 페이지의 모든 행이 모델 검증에 실패하면 빈 페이지 대신 `ResponseParseError`를
  낸다(예전에는 `iter_pages`가 그 자리에서 조용히 끝났다).
- 선언 건수로는 행이 있어야 하는 페이지에 항목이 없으면(`items` 구조 변경) 빈 페이지 대신
  `ResponseParseError`를 낸다.

- `DataGoKrClient.city_park`(전국도시공원정보표준데이터 15012890, `PublicCityPark`)와
  `DataGoKrClient.rural_experience_village`(전국농어촌체험휴양마을표준데이터 15013113,
  `PublicRuralExperienceVillage`)를 추가한다. 둘 다 Open API(`tn_pubr_public_cty_park_info_api`·
  `tn_pubr_public_frhl_exprn_vilage_api`)와 포털 공개 파일(`iter_file_pages()/iter_file_all()`,
  서비스키 없음)을 가진다. 2026-11-29 실측 18,376행·1,261행. 전국체육시설표준데이터(15096288)는
  공개 파일이 없어(헤더 `totalCount` 0) 넣지 않는다.
- `PublicTouristAttraction.instt_nm`(파일에만 있는 제공기관명).

- `parking`·`museum_art`·`tourist_attraction`도 `iter_file_pages()/iter_file_all()`로 포털 공개 파일
  (15012896·15017323·15021141)을 **서비스키 없이** 받는다 — 운영 키가 Open API에서 403
  (`SERVICE_KEY_IS_NOT_REGISTERED_ERROR`)을 받는 dataset이다. 파일을 가진 다섯 service가
  `StandardFileBackedService` 하나를 공유한다. 검산 규칙은 전통시장·특화거리와 같다.

- `traditional_market.iter_file_pages()/iter_file_all()`와 `special_street.iter_file_pages()/iter_file_all()`가
  포털 공개 파일 경로로 표준데이터 전체를 **서비스키 없이** 받는다(`services/standard_file.py`).
  선언 건수 0·5만 건 상한·짧은 페이지·기형 행·전후 메타데이터 변경은 거부하고, UTF-8(BOM)·CP949를
  모두 읽는다. 대문자 원천 컬럼은 소문자로 typed 필드에 대응하고 원문은 raw에 남긴다.
  `PublicTraditionalMarket.instt_nm` 추가(파일에만 있다).

- `DataGoKrClient.traditional_market`에 전국전통시장표준데이터(15012894,
  `tn_pubr_public_trdit_mrkt_api`) 조회와 `PublicTraditionalMarket` 모델을 추가한다.
  점포수·개설연도·좌표의 비숫자 표기는 행을 버리지 않고 None으로 두며 원문은 raw에 남는다.
  이 API는 서비스키마다 따로 활용신청해야 한다.

- `DataGoKrClient.train`에 TAGO 열차정보(15098552)의 도시·차량종류·역·예정 운행편
  비동기 조회를 추가한다. 실제 승인 확인은 별도이며 오프라인 계약 테스트로 검증한다.

- `DataGoKrClient.express_bus`와 `DataGoKrClient.intercity_bus`에 TAGO 터미널·도시·등급
  목록과 출발/도착 터미널 기준 운행정보 typed async 조회를 추가한다.

### Changed
- 관광지 행의 면적·수용인원·주차가능수·지정일자·기준일자·좌표 자유 표기는 행(과 파일 전체)을
  거부하지 않고 None으로 둔다(원문은 `raw`). 전통시장 기준일자와 같은 날짜 규칙을 공용 helper로 쓴다.
- TAGO 버스·열차의 성공 코드/본문/건수 계약을 검증한다. 비정상 응답은
  `ResponseParseError`로 구분하고 빈 `item`을 가짜 행으로 만들지 않는다.
- 열차 요금의 음수·불리언 값을 거부하고 날짜 객체를 항상 8자리로 직렬화한다.
- DataGoKrClient의 모든 조회·debug·저장을 async로 전환하고 페이지 순회를 async for로 제공한다.
- close()/동기 context manager를 aclose()/async with로 교체한다.
- 동일 AsyncTokenBucket으로 전체 서비스·HTTP 재시도·redirect의 TPS를 제어한다.
- max_rps(기본 5)와 공유 rate_limiter를 지원하고 전송 오류의 인증키 노출을 방지한다.


### Changed

- 문서 구조를 형제 저장소(`kor-travel-geo`) 컨벤션에 맞춰 재정리. `README.md`에
  배지, 제공 표면 표, 먼저 읽을 문서 표, 법적 고지를 추가하고 `docs/decisions.md`,
  `CHANGELOG.md`를 신설.
