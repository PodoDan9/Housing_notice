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

DATABASE_ID = None  # 실제 데이터베이스 ID (자동 해석)


def _get_children(block_id):
    url = f"https://api.notion.com/v1/blocks/{block_id}/children?page_size=100"
    res = requests.get(url, headers=HEADERS, timeout=30)
    if res.status_code != 200:
        print(f"블록 조회 실패 ({res.status_code}): {res.text[:500]}")
        return []
    return res.json().get("results", [])


def _find_child_database(block_id, depth=0):
    """페이지 안에 있는 인라인 데이터베이스(child_database) 블록 ID를 찾음"""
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
    """입력된 ID가 페이지 ID면, 안쪽의 데이터베이스 ID를 자동으로 찾아 반환"""
    global DATABASE_ID
    if DATABASE_ID:
        return DATABASE_ID

    # 1) 입력 ID를 바로 데이터베이스로 조회 시도
    res = requests.get(f"https://api.notion.com/v1/databases/{INPUT_ID}", headers=HEADERS, timeout=30)
    if res.status_code == 200:
        DATABASE_ID = INPUT_ID
        print("데이터베이스 ID 확인:", DATABASE_ID)
        return DATABASE_ID

    # 2) 데이터베이스가 아니면 페이지로 보고 자식 블록에서 child_database 찾기
    print(f"입력 ID 직접 조회 실패 ({res.status_code}) → 페이지 내부 데이터베이스 탐색 시도")
    found = _find_child_database(INPUT_ID)
    if found:
        DATABASE_ID = found.replace("-", "")
        print("페이지 내부에서 데이터베이스 ID 발견:", DATABASE_ID)
        return DATABASE_ID

    print("데이터베이스 ID를 찾지 못했습니다. 페이지에 통합이 연결되어 있는지 확인하세요.")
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

    # 상태(Status 속성): 기본 옵션명에 맞춤 (진행 중 / 완료)
    status_name = "진행 중"
    if notice.get("deadline"):
        try:
            deadline_date = datetime.strptime(notice["deadline"], "%Y-%m-%d").date()
            if deadline_date < datetime.now().date():
                status_name = "완료"
        except ValueError:
            pass

    properties = {
        "공고명": {"title": [{"text": {"content": notice["title"]}}]},
        "상태": {"status": {"name": status_name}},
        "기관": {"select": {"name": notice["source"]}},
        "유형": {"select": {"name": notice["type"]}},
        "지역": {"select": {"name": notice["region"]}},
    }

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
