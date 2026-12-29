import os
from collectors.myhome import collect_myhome_notices
from notion_client import resolve_database_id, get_existing_keys, save_to_notion


def main():
    print("=== 환경변수 확인 ===")
    for key in ["LH_API_KEY", "NOTION_TOKEN", "NOTION_DATABASE_ID"]:
        val = os.environ.get(key, "")
        print(f"{key}: 길이={len(val)}")
    print("====================")

    resolve_database_id()  # 데이터베이스 ID 자동 해석

    notices = collect_myhome_notices()
    print(f"수집된 후보 공고: {len(notices)}건")

    existing = get_existing_keys()
    print(f"노션 기존 항목 수: {len(existing)}건")

    saved = 0
    skipped = 0
    failed = 0

    for notice in notices:
        result = save_to_notion(notice, existing)
        if result == "saved":
            saved += 1
            existing.add(notice["title"])
            if notice.get("url"):
                existing.add(notice["url"])
            print(f"[저장] {notice['title']}")
        elif result == "skip":
            skipped += 1
            print(f"[중복건너뜀] {notice['title']}")
        else:
            failed += 1

    print(f"완료 — 저장 {saved}건 / 중복 {skipped}건 / 실패 {failed}건")


if __name__ == "__main__":
    main()
