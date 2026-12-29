import os
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib.parse import unquote
from datetime import datetime, timedelta
from common import NOTICE_TEMPLATE

_raw_key = os.environ.get("LH_API_KEY", "").strip()
SERVICE_KEY = unquote(_raw_key)

# 마이홈포털 공공임대주택 모집공고 조회 엔드포인트
BASE_URL = "https://apis.data.go.kr/1613000/HWSPR02/rsdtRcritNtcList"

# 성남시 3개 구 코드 (엑셀 참고문서 기준)
SEONGNAM_GU_CODES = ["131", "133", "135"]  # 수정구, 중원구, 분당구
BRTC_CODE_GYEONGGI = "41"

# 수집할 공급유형 (응답의 suplyTyNm에 포함 여부로 필터)
TARGET_SUPPLY_TYPES = ["국민임대", "행복주택"]


def _create_session_with_retry():
    session = requests.Session()
    retry = Retry(
        total=3,
        connect=3,
        backoff_factor=5,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    return session


def _fetch_page(session, signgu_code, page_no, num_of_rows=100):
    params = {
        "ServiceKey": SERVICE_KEY,
        "pageNo": page_no,
        "numOfRows": num_of_rows,
        "brtcCode": BRTC_CODE_GYEONGGI,
        "signguCode": signgu_code,
        "_type": "json",
    }
    res = session.get(BASE_URL, params=params, timeout=(10, 30))
    res.raise_for_status()
    return res.json()


def _extract_items(data):
    """마이홈포털 응답에서 공고 목록 추출 (구조 방어적 탐색)"""
    if isinstance(data, dict):
        # 표준 공공데이터 형식: response.body.items.item
        body = data.get("response", {}).get("body", {})
        items = body.get("items", {})
        if isinstance(items, dict):
            item = items.get("item", [])
            return item if isinstance(item, list) else ([item] if item else [])
        if isinstance(items, list):
            return items

        # 혹시 최상위에 바로 리스트가 있는 경우
        for key in ("items", "item", "list"):
            if isinstance(data.get(key), list):
                return data[key]

    if isinstance(data, list):
        return data
    return []


def collect_myhome_notices():
    session = _create_session_with_retry()
    all_items = []

    for gu_code in SEONGNAM_GU_CODES:
        print(f"=== 성남시 구 코드 {gu_code} 조회 시작 ===")
        page_no = 1
        while True:
            try:
                data = _fetch_page(session, gu_code, page_no)
            except Exception as e:
                print(f"API 호출 실패 (구 코드 {gu_code}, 페이지 {page_no}): {e}")
                break

            # 첫 페이지 응답 구조를 한 번 출력 (진단용)
            if page_no == 1:
                print(f"[구 코드 {gu_code}] 응답 앞부분:", str(data)[:800])

            items = _extract_items(data)
            if not items:
                print(f"구 코드 {gu_code} 페이지 {page_no}: 항목 없음")
                break

            all_items.extend(items)
            print(f"구 코드 {gu_code} 페이지 {page_no}: {len(items)}건 수집")

            # 결과가 요청한 수보다 적으면 마지막 페이지로 판단
            if len(items) < 100:
                break

            page_no += 1
            time.sleep(0.5)  # API 부하 방지

    print(f"전체 원본 공고 항목 수: {len(all_items)}")

    notices = []
    for item in all_items:
        if not isinstance(item, dict):
            continue

        title = (item.get("pblancNm") or "").strip()
        if not title:
            continue

        # 공급유형 필터 (국민임대 / 행복주택)
        supply_type_nm = (item.get("suplyTyNm") or "").strip()
        if not any(t in supply_type_nm for t in TARGET_SUPPLY_TYPES):
            continue

        # 성남시 확인 (안전장치)
        signgu_nm = (item.get("signguNm") or "").strip()
        if signgu_nm and "성남시" not in signgu_nm:
            continue

        # 노션 유형 매핑
        if "행복주택" in supply_type_nm:
            notice_type = "행복주택"
        elif "국민임대" in supply_type_nm:
            notice_type = "국민임대"
        else:
            notice_type = "기타"

        posted = (item.get("rcritPblancDe") or "")[:10].replace(".", "-")
        deadline = (item.get("endDe") or "")[:10].replace(".", "-")

        notice = NOTICE_TEMPLATE.copy()
        notice.update({
            "source": item.get("suplyInsttNm") or "LH",
            "title": title,
            "type": notice_type,
            "region": signgu_nm.replace("성남시 ", "") if signgu_nm else "성남",
            "posted_at": posted,
            "deadline": deadline,
            "url": item.get("url") or item.get("pcUrl") or "",
        })
        notices.append(notice)

    print(f"필터 후 공고 수: {len(notices)}")
    return notices
