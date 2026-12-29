import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib.parse import unquote
from datetime import datetime, timedelta
from common import NOTICE_TEMPLATE

# Secrets 값에 공백이 있거나, 실수로 Encoding 키(% 포함)를 넣은 경우를 대비해 보정
_raw_key = os.environ.get("LH_API_KEY", "").strip()
SERVICE_KEY = unquote(_raw_key)  # %2B 등을 +로 되돌림 (Decoding 키면 그대로 유지)

BASE_URL = "https://apis.data.go.kr/B552555/lhNoticeInfo1/getNoticeInfo1"

REGION_KEYWORDS = ["성남", "분당", "판교", "정자", "수정구", "중원구", "위례", "야탑", "서현"]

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

def _extract_items(data):
    if isinstance(data, dict) and isinstance(data.get("dsList"), list):
        return data["dsList"]

    body = data.get("response", {}).get("body", {})
    items = body.get("items", {})
    if isinstance(items, dict):
        item = items.get("item", [])
        return item if isinstance(item, list) else ([item] if item else [])
    if isinstance(items, list):
        return items
    return []

def collect_lh_notices():
    today = datetime.now()
    start = today - timedelta(days=30)

    params = {
        "ServiceKey": SERVICE_KEY,
        "PG_SZ": 100,
        "SCH_ST_DT": start.strftime("%Y-%m-%d"),
        "SCH_ED_DT": today.strftime("%Y-%m-%d"),
        "_type": "json",
    }

    session = _create_session_with_retry()
    res = session.get(BASE_URL, params=params, timeout=(10, 30))

    # ▼ 403 원인 확인용 진단 출력 (원인 파악 후에는 지워도 됨)
    print("=== LH API 진단 ===")
    print("상태코드:", res.status_code)
    print("Content-Type:", res.headers.get("Content-Type"))
    print("Server:", res.headers.get("Server"))
    print("응답 본문 앞부분:", res.text[:2000])
    print("===================")

    res.raise_for_status()

    try:
        data = res.json()
    except ValueError:
        print("JSON 파싱 실패. 응답이 JSON이 아닙니다.")
        return []

    item_list = _extract_items(data)
    if not item_list:
        print("수집된 원본 항목이 없습니다. 응답 구조를 확인하세요:", str(data)[:500])

    notices = []
    for item in item_list:
        title = (item.get("BBS_TL") or item.get("title") or "").strip()
        if not any(k in title for k in REGION_KEYWORDS):
            continue

        if "행복주택" in title:
            notice_type = "행복주택"
        elif "국민임대" in title:
            notice_type = "국민임대"
        else:
            notice_type = "기타"

        notice = NOTICE_TEMPLATE.copy()
        notice.update({
            "source": "LH",
            "title": title,
            "type": notice_type,
            "region": "성남",
            "posted_at": (item.get("BBS_CRT_DT") or item.get("regDt") or "")[:10],
            "deadline": (item.get("BBS_ED_DT") or item.get("endDt") or "")[:10],
            "url": item.get("BBS_URL") or item.get("url") or "",
        })
        notices.append(notice)

    return notices
