import os
import requests
from datetime import datetime

NOTION_TOKEN = os.environ["NOTION_TOKEN"]
DATABASE_ID = os.environ["NOTION_DATABASE_ID"]
NOTION_VERSION = "2022-06-28"

HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Content-Type": "application/json",
    "Notion-Version": NOTION_VERSION,
}

def get_existing_keys():
    """노션 표에 이미 저장된 공고의 링크/제목을 가져와 중복 저장을 방지"""
    url = f"https://api.notion.com/v1/databases/{DATABASE_ID}/query"
    existing = set()
    payload = {"page_size": 100}

    res = requests.post(url, headers=HEADERS, json=payload, timeout=30)
    if res.status_code != 200:
        print(f"노션 조회 실패 ({res.status_code}): {res.text}")
        return existing

    results = res.json().get("results", [])
    for page in results:
        props = page.get("properties", {})

        # 링크
        link_prop = props.get("링크", {})
        if link_prop.get("url"):
            existing.add(link_prop["url"])

        # 공고명
        title_prop = props.get("공고명", {})
        titles = title_prop.get("title", [])
        if titles:
            plain = "".join(t.get("plain_text", "") for t in titles).strip()
            if plain:
                existing.add(plain)

    return existing

def save_to_notion(notice, existing_keys):
    # 중복 체크 (링크 또는 공고명이 이미 있으면 건너뜀)
    if notice["url"] and notice["url"] in existing_keys:
        return "skip"
    if notice["title"] in existing_keys:
        return "skip"

    status = "마감"
    if notice.get("deadline"):
        try:
            deadline_date = datetime.strptime(notice["deadline"], "%Y-%m-%d").date()
            if deadline_date >= datetime.now().date():
                status = "접수중"
        except ValueError:
            status = "접수중"
    else:
        status = "접수중"

    properties = {
        "공고명": {"title": [{"text": {"content": notice["title"]}}]},
        "기관": {"select": {"name": notice["source"]}},
        "유형": {"select": {"name": notice["type"]}},
        "지역": {"select": {"name": notice["region"]}},
        "상태": {"select": {"name": status}},
    }

    if notice.get("url"):
        properties["링크"] = {"url": notice["url"]}
    if notice.get("posted_at"):
        properties["공고일"] = {"date": {"start": notice["posted_at"]}}
    if notice.get("deadline"):
        properties["마감일"] = {"date": {"start": notice["deadline"]}}

    payload = {
        "parent": {"database_id": DATABASE_ID},
        "properties": properties,
    }

    res = requests.post(
        "https://api.notion.com/v1/pages",
        headers=HEADERS,
        json=payload,
        timeout=30,
    )
    if res.status_code not in (200, 201):
        print(f"노션 저장 실패 ({res.status_code}): {res.text}")
        return "fail"

    return "saved"
