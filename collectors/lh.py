import os
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from datetime import datetime, timedelta
from common import NOTICE_TEMPLATE

SERVICE_KEY = os.environ["LH_API_KEY"]
BASE_URL = "https://apis.data.go.kr/B552555/lhNoticeInfo1/getNoticeInfo1"

REGION_KEYWORDS = ["성남", "분당", "판교", "정자", "수정구", "중원구", "위례", "야탑", "서현"]

def _create_session_with_retry():
    """타임아웃 등 일시적 네트워크 오류 시 자동 재시도하는 세션 생성"""
    session = requests.Session()
    retry = Retry(
        total=3,                 # 최대 3회 재시도
        connect=3,               # 연결 실패 시 재시도
        backoff_factor=5,        # 재시도 간 대기 시간 (5초 → 10초 → 20초)
        status_forcelist=[429, 500, 502, 503, 504],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    return session

def _extract_items(data):
    # ... (기존과 동일)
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
    }

    session = _create_session_with_retry()
    res = session.get(BASE_URL, params=params, timeout=(10, 30))  # 연결 10초, 응답 30초
    res.raise_for_status()
    data = res.json()

    # ... (이하 기존과 동일)
