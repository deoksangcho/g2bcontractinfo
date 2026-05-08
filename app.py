from __future__ import annotations

import json
import math
import os
import time
from datetime import date, datetime, timedelta
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode
from urllib.request import Request, urlopen

import streamlit as st


REGION_API_URL = "https://apis.data.go.kr/1741000/StanReginCd/getStanReginCdList"
CONTRACT_API_URL = "https://apis.data.go.kr/1230000/ao/CntrctInfoService/getCntrctInfoListThng"
DEFAULT_ROWS_PER_PAGE = 100
MAX_API_PAGES_PER_SEARCH = 500

FALLBACK_GYEONGGI_REGIONS = [
    "가평군",
    "고양시",
    "과천시",
    "광명시",
    "광주시",
    "구리시",
    "군포시",
    "김포시",
    "남양주시",
    "동두천시",
    "부천시",
    "성남시",
    "수원시",
    "시흥시",
    "안산시",
    "안성시",
    "안양시",
    "양주시",
    "양평군",
    "여주시",
    "연천군",
    "오산시",
    "용인시",
    "의왕시",
    "의정부시",
    "이천시",
    "파주시",
    "평택시",
    "포천시",
    "하남시",
    "화성시",
]


st.set_page_config(
    page_title="G2B 경기 계약현황 검색",
    page_icon="",
    layout="wide",
)


class ApiError(Exception):
    pass


def get_secret(name: str) -> str:
    try:
        value = st.secrets.get(name, "")
        if value:
            return str(value)
    except Exception:
        pass
    try:
        value = st.secrets.get("g2b", {}).get("service_key", "")
        if value:
            return str(value)
    except Exception:
        pass
    return os.environ.get(name, "")


def normalize_service_key(value: str) -> str:
    value = value.strip()
    if "%" in value:
        return unquote(value)
    return value


def fetch_json(url: str, params: dict[str, Any], service_key: str) -> dict[str, Any]:
    merged = dict(params)
    key_name = "ServiceKey" if "StanReginCd" in url else "serviceKey"
    merged[key_name] = normalize_service_key(service_key)
    request_url = f"{url}?{urlencode(merged, doseq=True)}"
    request = Request(
        request_url,
        headers={
            "Accept": "application/json",
            "User-Agent": "g2b-contract-info-streamlit/0.1",
        },
    )
    try:
        with urlopen(request, timeout=25) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:240].replace("\n", " ")
        raise ApiError(f"외부 API HTTP 오류: {exc.code} {detail}") from exc
    except (TimeoutError, URLError) as exc:
        raise ApiError(f"외부 API 연결 오류: {exc}") from exc

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        snippet = raw[:180].replace("\n", " ")
        raise ApiError(f"외부 API가 JSON이 아닌 응답을 반환했습니다: {snippet}") from exc


def normalize_items(data: Any) -> list[dict[str, Any]]:
    body = data.get("response", {}).get("body", {}) if isinstance(data, dict) else {}
    items = body.get("items", [])
    if isinstance(items, dict):
        item = items.get("item", items)
        if isinstance(item, list):
            return [row for row in item if isinstance(row, dict)]
        if isinstance(item, dict):
            return [item]
        return []
    if isinstance(items, list):
        return [row for row in items if isinstance(row, dict)]
    return []


def total_count(data: Any) -> int:
    body = data.get("response", {}).get("body", {}) if isinstance(data, dict) else {}
    try:
        return int(body.get("totalCount", 0))
    except (TypeError, ValueError):
        return 0


@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def load_regions(service_key: str) -> tuple[list[str], str]:
    try:
        data = fetch_json(
            REGION_API_URL,
            {
                "pageNo": 1,
                "numOfRows": 500,
                "type": "json",
                "locatadd_nm": "경기도",
            },
            service_key,
        )
    except ApiError as exc:
        return FALLBACK_GYEONGGI_REGIONS, f"법정동코드 API 호출 실패로 내장 목록을 사용 중입니다. 원인: {exc}"

    regions: list[str] = []
    seen: set[str] = set()
    for row in normalize_items(data):
        address = str(row.get("locatadd_nm", "")).strip()
        sgg = str(row.get("sgg_cd", "")).strip()
        umd = str(row.get("umd_cd", "")).strip()
        ri = str(row.get("ri_cd", "")).strip()
        name = str(row.get("locallow_nm", "")).strip()
        if not address.startswith("경기도") or sgg in {"", "000"}:
            continue
        if umd not in {"", "000"} or ri not in {"", "00"}:
            continue
        if name and name not in seen:
            seen.add(name)
            regions.append(name)

    if not regions:
        return FALLBACK_GYEONGGI_REGIONS, "법정동코드 API 응답에서 시군구를 찾지 못해 내장 목록을 사용 중입니다."
    return sorted(regions), ""


def text_blob(row: dict[str, Any], keys: list[str] | None = None) -> str:
    values = row.values() if keys is None else [row.get(key, "") for key in keys]
    return " ".join(str(value or "") for value in values).casefold()


def region_terms(region: str) -> list[str]:
    normalized = region.casefold().strip()
    terms = [normalized] if normalized else []
    if normalized.endswith(("시", "군", "구")) and len(normalized) > 1:
        terms.append(normalized[:-1])
    return terms


def matches_contract(row: dict[str, Any], keyword: str, region: str, org_mode: str) -> bool:
    keyword = keyword.casefold().strip()
    terms = region_terms(region)
    keyword_keys = [
        "prdctNm",
        "cntrctNm",
        "cntrctCn",
        "dtilPrdctClsfcNoNm",
        "corpNm",
        "corpList",
        "pubPrcrmntClsfcNm",
    ]
    org_keys = [
        "dminsttNm",
        "cntrctInsttNm",
        "orderInsttNm",
        "dminsttOfclNm",
        "insttNm",
        "dminsttList",
        "cntrctInsttJrsdctnDivNm",
    ]
    if keyword and keyword not in text_blob(row, keyword_keys) and keyword not in text_blob(row):
        return False
    if terms:
        org_text = text_blob(row, org_keys if org_mode == "기관명 중심" else None)
        if not any(term in org_text for term in terms):
            return False
    return True


def parse_g2b_list(value: Any, index: int) -> str:
    text = str(value or "")
    if not text.startswith("[") or "^" not in text:
        return ""
    first = text.strip("[]").split(",")[0]
    parts = first.split("^")
    return parts[index].strip() if len(parts) > index else ""


def first_value(row: dict[str, Any], keys: list[str]) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def format_row(row: dict[str, Any]) -> dict[str, Any]:
    amount = first_value(row, ["thtmCntrctAmt", "totCntrctAmt", "cntrctAmt", "cntrctPrce", "sumAmt"])
    try:
        amount_value: int | None = int(float(str(amount).replace(",", ""))) if amount else None
    except ValueError:
        amount_value = None
    return {
        "계약일": first_value(row, ["cntrctDate", "cntrctCnclsDate", "rgstDt"]),
        "계약명": first_value(row, ["cntrctNm", "prdctNm", "cntrctCn", "bidNtceNm"]),
        "수요기관": first_value(row, ["dminsttNm", "orderInsttNm"]) or parse_g2b_list(row.get("dminsttList"), 2),
        "계약기관": first_value(row, ["cntrctInsttNm", "insttNm"]),
        "업체": first_value(row, ["corpNm", "cntrctEntrpsNm", "sucsfbidEntrpsNm"]) or parse_g2b_list(row.get("corpList"), 3),
        "금액": amount_value,
        "계약방법": first_value(row, ["cntrctCnclsMthdNm", "cntrctMthdNm", "cntrctTyNm", "bidMthdNm"]),
        "계약번호": first_value(row, ["untyCntrctNo", "cntrctNo", "cntrctRefNo", "bidNtceNo"]),
        "상세URL": first_value(row, ["cntrctDtlInfoUrl", "cntrctInfoUrl"]),
    }


def date_to_api(value: date, end_of_day: bool = False) -> str:
    suffix = "2359" if end_of_day else "0000"
    return value.strftime("%Y%m%d") + suffix


def search_contracts(
    service_key: str,
    begin: date,
    end: date,
    keyword: str,
    region: str,
    org_mode: str,
    rows_per_page: int,
    page_limit: int,
    scan_all: bool,
) -> dict[str, Any]:
    first = fetch_json(
        CONTRACT_API_URL,
        {
            "pageNo": 1,
            "numOfRows": rows_per_page,
            "inqryDiv": 1,
            "inqryBgnDt": date_to_api(begin),
            "inqryEndDt": date_to_api(end, end_of_day=True),
            "type": "json",
        },
        service_key,
    )
    api_total = total_count(first)
    total_pages = max(1, math.ceil(api_total / rows_per_page)) if api_total else 1
    pages_to_scan = total_pages if scan_all else min(page_limit, total_pages)
    pages_to_scan = min(pages_to_scan, MAX_API_PAGES_PER_SEARCH)

    matched = [row for row in normalize_items(first) if matches_contract(row, keyword, region, org_mode)]
    progress = st.progress(1 / pages_to_scan if pages_to_scan else 1)
    status = st.empty()

    for page_no in range(2, pages_to_scan + 1):
        status.caption(f"{page_no:,}/{pages_to_scan:,} 페이지 조회 중")
        data = fetch_json(
            CONTRACT_API_URL,
            {
                "pageNo": page_no,
                "numOfRows": rows_per_page,
                "inqryDiv": 1,
                "inqryBgnDt": date_to_api(begin),
                "inqryEndDt": date_to_api(end, end_of_day=True),
                "type": "json",
            },
            service_key,
        )
        matched.extend(row for row in normalize_items(data) if matches_contract(row, keyword, region, org_mode))
        progress.progress(page_no / pages_to_scan)
        time.sleep(0.03)

    status.empty()
    progress.empty()
    return {
        "rows": [format_row(row) for row in matched],
        "api_total": api_total,
        "total_pages": total_pages,
        "scanned_pages": pages_to_scan,
        "truncated": pages_to_scan < total_pages,
    }


def validate_dates(begin: date, end: date) -> list[str]:
    warnings: list[str] = []
    if begin > end:
        warnings.append("조회 시작일은 종료일보다 늦을 수 없습니다.")
    days = (end - begin).days + 1
    if days > 31:
        warnings.append(
            "공식 명세에서 날짜 범위 제한은 확인되지 않았지만, 계약 건수가 많아질 수 있어 월 단위 조회를 권장합니다."
        )
    return warnings


def main() -> None:
    st.title("G2B 경기 계약현황 검색")
    st.caption("나라장터 물품 계약현황을 경기도 시군구와 물품명 키워드로 조회합니다.")

    service_key = get_secret("G2B_SERVICE_KEY")
    with st.sidebar:
        st.header("설정")
        if not service_key:
            service_key = st.text_input("G2B 인증키", type="password", help="Streamlit 배포 시 Secrets에 저장하세요.")
        st.caption("Streamlit Cloud에서는 `G2B_SERVICE_KEY` secret으로 저장하는 방식을 권장합니다.")

    if not service_key:
        st.warning("G2B 인증키가 필요합니다. Streamlit Secrets 또는 사이드바 입력값을 설정하세요.")
        return

    regions, region_warning = load_regions(service_key)
    if region_warning:
        st.info(region_warning)

    today = date.today()
    default_end = min(today, date(2025, 1, 31))
    default_begin = default_end.replace(day=1)

    with st.form("search_form"):
        col1, col2, col3, col4 = st.columns([1.1, 1.4, 1, 1])
        region = col1.selectbox("시군구", ["경기도 전체"] + regions)
        keyword = col2.text_input("물품명 키워드", value="게시판")
        begin = col3.date_input("조회 시작일", value=default_begin)
        end = col4.date_input("조회 종료일", value=default_end)

        col5, col6, col7, col8 = st.columns([1, 1, 1, 1])
        org_mode = col5.selectbox("지역 필터 방식", ["전체 필드", "기관명 중심"], index=0)
        rows_per_page = col6.selectbox("페이지당 API 건수", [50, 100], index=1)
        page_limit = col7.number_input("최대 스캔 페이지", min_value=1, max_value=MAX_API_PAGES_PER_SEARCH, value=20)
        scan_all = col8.checkbox("전체 페이지 스캔", value=False)
        submitted = st.form_submit_button("조회", use_container_width=True)

    selected_region = "" if region == "경기도 전체" else region
    for warning in validate_dates(begin, end):
        st.warning(warning)

    with st.expander("날짜 범위와 스캔 페이지 처리 기준", expanded=False):
        st.write(
            "조달청 계약정보서비스 명세에서 조회 시작일/종료일의 고정 최대 기간 제한은 확인되지 않았습니다. "
            "대신 응답의 `totalCount`를 기준으로 전체 페이지 수를 계산합니다."
        )
        st.write(
            "`전체 페이지 스캔`을 끄면 `최대 스캔 페이지`까지만 조회하며, 그 이후 페이지에 조건과 맞는 물품이 있으면 결과에서 빠질 수 있습니다. "
            "이 경우 조회 후 경고를 표시합니다. 누락 없이 보려면 전체 페이지 스캔을 켜거나 기간을 월/주 단위로 줄이세요."
        )

    if not submitted:
        return

    errors = validate_dates(begin, end)
    if errors and begin > end:
        st.error("날짜 조건을 수정한 뒤 다시 조회하세요.")
        return

    with st.spinner("나라장터 계약 데이터를 조회 중입니다."):
        try:
            result = search_contracts(
                service_key=service_key,
                begin=begin,
                end=end,
                keyword=keyword,
                region=selected_region,
                org_mode=org_mode,
                rows_per_page=rows_per_page,
                page_limit=int(page_limit),
                scan_all=scan_all,
            )
        except ApiError as exc:
            st.error(str(exc))
            return

    st.subheader("조회 결과")
    st.write(
        f"필터 결과 {len(result['rows']):,}건 / API 전체 {result['api_total']:,}건 / "
        f"스캔 {result['scanned_pages']:,}페이지 / 전체 {result['total_pages']:,}페이지"
    )
    if result["truncated"]:
        st.warning(
            "설정한 스캔 페이지 이후에도 API 결과가 남아 있습니다. "
            "뒤쪽 페이지에 조건과 맞는 계약이 있으면 현재 결과에는 포함되지 않습니다."
        )

    if result["rows"]:
        st.dataframe(result["rows"], use_container_width=True, hide_index=True)
        st.download_button(
            "CSV 다운로드",
            data="\ufeff" + rows_to_csv(result["rows"]),
            file_name=f"g2b_contracts_{begin:%Y%m%d}_{end:%Y%m%d}.csv",
            mime="text/csv",
        )
    else:
        st.info("조건에 맞는 계약이 없습니다.")


def rows_to_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    import csv
    from io import StringIO

    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


if __name__ == "__main__":
    main()
