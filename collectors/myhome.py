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

BASE_URL = "https://apis.data.go.kr/1613000/HWSPR02/rsdtRcritNtcList"

# 경기도 코드만 사용 (signguCode는 보내지 않음)
BRTC_CODE_GYEONGGI = "41"

# 응답의 signguNm에서 이 키워드가 포함된 항목만 성남시로 간주
SEONGNAM_KEYWORDS = ["성남시", "성남"]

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


def _fetch_page(session, page_no, num_of_rows=100):
    params = {
        "ServiceKey": SERVICE_KEY,
        "pageNo": page_no,
        "numOfRows": num_of_rows,
        "brtcCode": BRTC_CODE_GYEONGGI,
        "_type": "json",
    }
    res = session.get(BASE_URL, params=params, timeout=(10, 30))
    res.raise_for_status()
    return res.json()


def _extract_items(data):
    if isinstance(data, dict):
        body = data.get("response", {}).get("body", {})
        items = body.get("items", {})
        if isinstance(items, dict):
            item = items.get("item", [])
            return item if isinstance(item, list) else ([item] if item else [])
        if isinstance(items, list):
            return items
        for key in ("items", "item", "list"):
            if isinstance(data.get(key), list):
                return data[key]
    if isinstance(data, list):
        return data
    return []


def _is_seongnam(signgu_nm):
    if not signgu_nm:
        return False
    return any(k in signgu_nm for k in SEONGNAM_KEYWORDS)


def collect_myhome_notices():
    session = _create_session_with_retry()
    all_items = []
    page_no = 1

    while True:
        try:
            data = _fetch_page(session, page_no)
        except Exception as e:
            print(f"API 호출 실패 (페이지 {page_no}): {e}")
            break

        if page_no == 1:
            print("=== 마이홈 API 첫 페이지 응답 앞부분 ===")
            print(str(data)[:1200])

        # NODATA_ERROR 확인
        header = data.get("response", {}).get("header", {})
        if header.get("resultCode") == "03":
            print("NODATA_ERROR: 조회 결과가 없습니다.")
            print("→ ① 경기도에 공고가 없는지, ② 해외 IP 차단인지 확인이 필요합니다.")
            break

        items = _extract_items(data)
        if not items:
            print(f"페이지 {page_no}: 항목 없음")
            break

        all_items.extend(items)
        print(f"페이지 {page_no}: {len(items)}건 수집")

        if len(items) < 100:
            break

        page_no += 1
        time.sleep(0.5)

    print(f"경기도 전체 원본 항목 수: {len(all_items)}")

    notices = []
    for item in all_items:
        if not isinstance(item, dict):
            continue

        signgu_nm = (item.get("signguNm") or "").strip()
        if not _is_seongnam(signgu_nm):
            continue

        title = (item.get("pblancNm") or "").strip()
        if not title:
            continue

        supply_type_nm = (item.get("suplyTyNm") or "").strip()
        if not any(t in supply_type_nm for t in TARGET_SUPPLY_TYPES):
            continue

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

    print(f"성남시 + 공급유형 필터 후 공고 수: {len(notices)}")
    return notices
