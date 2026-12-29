import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib.parse import unquote
from datetime import datetime, timedelta
from common import NOTICE_TEMPLATE

_raw_key = os.environ.get("LH_API_KEY", "").strip()
SERVICE_KEY = unquote(_raw_key)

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
    """LH API 응답(최상위 list 또는 dict)에서 공고 목록을 꺼냄"""
    # 1) 최상위가 리스트인 경우 (LH 실제 응답 형식)
    if isinstance(data, list):
        for part in data:
            if isinstance(part, dict):
                if isinstance(part.get("dsList"), list):
                    return part["dsList"]
                if "response" in part:
                    return _extract_items(part)
        return []

    # 2) 최상위가 딕셔너리인 경우
    if isinstance(data, dict):
        if isinstance(data.get("dsList"), list):
            return data["dsList"]
        if "dsSch" in data or "resHeader" in data:
            return []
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
        "PG": 1,
        "SCH_ST_DT": start.strftime("%Y.%m.%d"),
        "SCH_ED_DT": today.strftime("%Y.%m.%d"),
        "_type": "json",
    }

    session = _create_session_with_retry()
    res = session.get(BASE_URL, params=params, timeout=(10, 30))

    print("=== LH API 진단 ===")
    print("상태코드:", res.status_code)
    print("Content-Type:", res.headers.get("Content-Type"))
    print("요청 날짜:", params["SCH_ST_DT"], "~", params["SCH_ED_DT"])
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
        print("dsList가 비어 있습니다. 날짜 형식 또는 게시판 코드(SL_BBS_KD_CD) 확인 필요")
        return []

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
