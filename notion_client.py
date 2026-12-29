import os
import requests
from datetime import datetime

_raw_id = os.environ.get("NOTION_DATABASE_ID", "").strip()
INPUT_ID = _raw_id.replace("-", "").replace(" ", "")

NOTION_TOKEN = os.environ.get("NOTION_TOKEN", "").strip()
NOTION_VERSION = "2022-06-28"

HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Content-Type": "application/json",
    "Notion-Version": NOTION_VERSION,
}

DATABASE_ID = None
STATUS_OPTIONS = None  # 노션 표의 실제 상태 옵션 목록 캐시


def _get_children(block_id):
    url = f"https://api.notion.com/v1/blocks/{block_id}/children?page_size=100"
    res = requests.get(url, headers=HEADERS, timeout=30)
    if res.status_code != 200:
        print(f"블록 조회 실패 ({res.status_code}): {res.text[:500]}")
        return []
    return res.json().get("results", [])


def _find_child_database(block_id, depth=0):
    if depth > 3:
        return None
    for block in _get_children(block_id):
        btype = block.get("type")
        if btype == "child_database":
            return block.get("id")
        if block.get("has_children"):
            found = _find_child_database(block["id"], depth + 1)
            if found:
                return found
    return None


def resolve_database_id():
    global DATABASE_ID
    if DATABASE_ID:
        return DATABASE_ID

    res = requests.get(f"https://api.notion.com/v1/databases/{INPUT_ID}", headers=HEADERS, timeout=30)
    if res.status_code == 200:
        DATABASE_ID = INPUT_ID
        print("데이터베이스 ID 확인:", DATABASE_ID)
        return DATABASE_ID

    print(f"입력 ID 직접 조회 실패 ({res.status_code}) → 페이지 내부 데이터베이스 탐색 시도")
    found = _find_child_database(INPUT_ID)
    if found:
        DATABASE_ID = found.replace("-", "")
        print("페이지 내부에서 데이터베이스 ID 발견:", DATABASE_ID)
        return DATABASE_ID

    print("데이터베이스 ID를 찾지 못했습니다. 페이지에 통합이 연결되어 있는지 확인하세요.")
    return None


def _load_status_options(db_id):
    """노션 DB 스키마에서 '상태' 속성의 실제 옵션 이름 목록을 읽어옴"""
    global STATUS_OPTIONS
    if STATUS_OPTIONS is not None:
        return STATUS_OPTIONS

    res = requests.get(f"https://api.notion.com/v1/databases/{db_id}", headers=HEADERS, timeout=30)
    if res.status_code != 200:
        print(f"DB 스키마 조회 실패 ({res.status_code}): {res.text[:500]}")
        STATUS_OPTIONS = []
        return STATUS_OPTIONS

    props = res.json().get("properties", {})
    status_prop = props.get("상태", {})
    ptype = status_prop.get("type")

    options = []
    if ptype == "status":
        options = [
            o.get("name")
            for o in status_prop.get("status", {}).get("options", [])
            if o.get("name")
        ]
    elif ptype == "select":
        options = [
            o.get("name")
            for o in status_prop.get("select", {}).get("options", [])
            if o.get("name")
        ]

    STATUS_OPTIONS = options
    print(f"노션 '상태' 속성 타입: {ptype} / 실제 옵션 목록: {options}")
    return STATUS_OPTIONS


def _pick_status_option(desired, options):
    """원하는 상태(시작 전/진행 중/완료)에 맞는 실제 옵션명을 찾아 반환. 없으면 None"""
    if not options:
        return None

    norm = lambda s: s.replace(" ", "").lower()
    desired_norm = norm(desired)

    # 1) 정확히 일치
    for opt in options:
        if norm(opt) == desired_norm:
            return opt

    # 2) 키워드 부분 일치
    keyword_map = {
        "시작 전": ["시작전", "시작", "예정", "전"],
        "진행 중": ["진행중", "진행", "접수", "모집", "중"],
        "완료": ["완료", "마감", "종료", "완"],
    }
    for kw in keyword_map.get(desired, []):
        for opt in options:
            if kw in norm(opt):
                return opt

    return None


def get_existing_keys():
    db_id = resolve_database_id()
    existing = set()
    if not db_id:
        return existing

    url = f"https://api.notion.com/v1/databases/{db_id}/query"
    payload = {"page_size": 100}
    res = requests.post(url, headers=HEADERS, json=payload, timeout=30)

    if res.status_code != 200:
        print(f"노션 조회 실패 ({res.status_code}): {res.text[:1000]}")
        return existing

    for page in res.json().get("results", []):
        props = page.get("properties", {})

        url_prop = props.get("URL", {})
        if url_prop.get("url"):
            existing.add(url_prop["url"])

        title_prop = props.get("공고명", {})
        titles = title_prop.get("title", [])
        if titles:
            plain = "".join(t.get("plain_text", "") for t in titles).strip()
            if plain:
                existing.add(plain)

    return existing


def save_to_notion(notice, existing_keys):
    db_id = resolve_database_id()
    if not db_id:
        return "fail"

    if notice.get("url") and notice["url"] in existing_keys:
        return "skip"
    if notice.get("title") and notice["title"] in existing_keys:
        return "skip"

    today = datetime.now().date()
    start_date = None
    end_date = None
    if notice.get("posted_at"):
        try:
            start_date = datetime.strptime(notice["posted_at"], "%Y-%m-%d").date()
        except ValueError:
            pass
    if notice.get("deadline"):
        try:
            end_date = datetime.strptime(notice["deadline"], "%Y-%m-%d").date()
        except ValueError:
            pass

    desired_status = "진행 중"
    if start_date and today < start_date:
        desired_status = "시작 전"
    elif end_date and today > end_date:
        desired_status = "완료"

    properties = {
        "공고명": {"title": [{"text": {"content": notice["title"]}}]},
        "기관": {"select": {"name": notice["source"]}},
        "유형": {"select": {"name": notice["type"]}},
        "지역": {"select": {"name": notice["region"]}},
    }

    # 노션 표에 실제로 존재하는 상태 옵션 중에서 선택
    status_options = _load_status_options(db_id)
    actual_status = _pick_status_option(desired_status, status_options)
    if actual_status:
        # 상태 속성이 status 타입인지 select 타입인지에 따라 형식이 다를 수 있음
        db_res = requests.get(f"https://api.notion.com/v1/databases/{db_id}", headers=HEADERS, timeout=30)
        ptype = "status"
        if db_res.status_code == 200:
            ptype = db_res.json().get("properties", {}).get("상태", {}).get("type", "status")
        if ptype == "status":
            properties["상태"] = {"status": {"name": actual_status}}
        else:
            properties["상태"] = {"select": {"name": actual_status}}
    else:
        print(f"경고: '{desired_status}'에 맞는 상태 옵션이 없어 상태를 비우고 저장합니다. (실제 옵션: {status_options})")

    if notice.get("url"):
        properties["URL"] = {"url": notice["url"]}
    if notice.get("posted_at"):
        properties["시작일"] = {"date": {"start": notice["posted_at"]}}
    if notice.get("deadline"):
        properties["마감일"] = {"date": {"start": notice["deadline"]}}

    payload = {
        "parent": {"database_id": db_id},
        "properties": properties,
    }

    res = requests.post(
        "https://api.notion.com/v1/pages",
        headers=HEADERS,
        json=payload,
        timeout=30,
    )
    if res.status_code not in (200, 201):
        print(f"노션 저장 실패 ({res.status_code}): {res.text[:1000]}")
        return "fail"

    return "saved"
