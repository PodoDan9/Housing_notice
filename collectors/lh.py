import os
import requests
from datetime import datetime, timedelta
from common import NOTICE_TEMPLATE

SERVICE_KEY = os.environ["LH_API_KEY"]
BASE_URL = "https://apis.data.go.kr/B552555/lhNoticeInfo1/getNoticeInfo1"

# 성남 및 인근 지역 키워드 (원하는 동네 이름을 추가/수정하세요)
REGION_KEYWORDS = ["성남", "분당", "판교", "정자", "수정구", "중원구", "위례", "야탑", "서현"]

def _extract_items(data):
    """LH API 응답에서 공고 목록을 꺼냄 (응답 구조 2가지 모두 대응)"""
    # 1) LH 자체 형식: 최상위에 dsList
    if isinstance(data, dict) and isinstance(data.get("dsList"), list):
        return data["dsList"]

    # 2) 표준 공공데이터 형식: response.body.items.item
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
        "ServiceKey": SERVICE_KEY,  # Decoding 키
        "PG_SZ": 100,
        "SCH_ST_DT": start.strftime("%Y-%m-%d"),
        "SCH_ED_DT": today.strftime("%Y-%m-%d"),
    }

    res = requests.get(BASE_URL, params=params, timeout=30)
    res.raise_for_status()
    data = res.json()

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
