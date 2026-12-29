import os
import time
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib.parse import unquote
from datetime import datetime
from common import NOTICE_TEMPLATE

_raw_key = os.environ.get("LH_API_KEY", "").strip()
SERVICE_KEY = unquote(_raw_key)

BASE_URL = "https://apis.data.go.kr/1613000/HWSPR02/rsdtRcritNtcList"
BRTC_CODE_GYEONGGI = "41"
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


def _format_date(val):
    if not val:
        return ""
    digits = "".join(ch for ch in str(val) if ch.isdigit())
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return ""


def _extract_items(data):
    if not isinstance(data, dict):
        return []
    body = data.get("response", {}).get("body", {})
    if not isinstance(body, dict):
        return []

    # 마이홈 실제 응답: body.item 이 바로 리스트
    direct_item = body.get("item")
    if isinstance(direct_item, list):
        return direct_item
    if isinstance(direct_item, dict):
        return [direct_item]

    # 표준 형식: body.items.item
    items = body.get("items")
    if isinstance(items, dict):
        item = items.get("item")
        if isinstance(item, list):
            return item
        if isinstance(item, dict):
            return [item]
    if isinstance(items, list):
        return items

    return []


def _get_recent_months(count=6):
    today = datetime.now()
    y, m = today.year, today.month
    res = []
    for _ in range(count):
        res.append(f"{y:04d}{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return res


def collect_myhome_notices():
    session = _create_session_with_retry()
    months = _get_recent_months(6)
    seen = set()
    all_items = []

    for month in months:
        page_no = 1
        while True:
            params = {
                "ServiceKey": SERVICE_KEY,
                "pageNo": page_no,
                "numOfRows": 100,
                "brtcCode": BRTC_CODE_GYEONGGI,
                "rcritPblancMonth": month,
                "_type": "json",
            }
            try:
                res = session.get(BASE_URL, params=params, timeout=(10, 30))
                res.raise_for_status()
                data = res.json()
            except Exception as e:
                print(f"[{month}] API 호출 실패 (페이지 {page_no}): {e}")
                break

            header = data.get("response", {}).get("header", {})
            code = header.get("resultCode")
            if code == "03":
                break
            if code != "00":
                print(f"[{month}] API 오류: {header}")
                break

            items = _extract_items(data)
            if not items:
                break

            for it in items:
                if not isinstance(it, dict):
                    continue
                key = (it.get("pblancId"), it.get("houseSn"))
                if key not in seen:
                    seen.add(key)
                    all_items.append(it)

            body = data.get("response", {}).get("body", {})
            total = int(body.get("totalCount", 0) or 0)
            if page_no * 100 >= total:
                break
            page_no += 1
            time.sleep(0.3)

    print(f"최근 {len(months)}개월 경기도 전체 고유 공고 수: {len(all_items)}")

    seongnam_items = []
    for item in all_items:
        signgu_nm = (item.get("signguNm") or "").strip()
        if "성남" in signgu_nm:
            seongnam_items.append(item)

    print(f"성남시 공고 수 (공급유형 필터 전): {len(seongnam_items)}")
    if seongnam_items:
        types = set((it.get("suplyTyNm") or "").strip() for it in seongnam_items)
        print("성남시 공급유형 목록:", sorted(types))

    notices = []
    for item in seongnam_items:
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

        signgu_nm = (item.get("signguNm") or "").strip()
        region = signgu_nm.replace("성남시 ", "").strip() or "성남"

        rcrit_pblanc = _format_date(item.get("rcritPblancDe"))
        begin_de = _format_date(item.get("beginDe"))
        end_de = _format_date(item.get("endDe"))
        start_date = begin_de or rcrit_pblanc

        notice = NOTICE_TEMPLATE.copy()
        notice.update({
            "source": (item.get("suplyInsttNm") or "LH").strip(),
            "title": title,
            "type": notice_type,
            "region": region,
            "posted_at": start_date,
            "deadline": end_de,
            "url": item.get("pcUrl") or item.get("url") or "",
        })
        notices.append(notice)

    print(f"성남시 + 공급유형 필터 후 공고 수: {len(notices)}")
    return notices
