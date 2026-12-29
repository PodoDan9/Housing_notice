# 공고 데이터의 공통 형식
# 나중에 GH 수집기를 추가해도 이 형식만 맞추면 노션 저장 코드를 그대로 재사용할 수 있습니다.
NOTICE_TEMPLATE = {
    "source": "",      # 기관: LH / GH
    "title": "",       # 공고명
    "type": "",        # 유형: 행복주택 / 국민임대 / 기타
    "region": "",      # 지역: 성남 / 분당 / 판교 등
    "posted_at": "",   # 게시일 (YYYY-MM-DD)
    "deadline": "",    # 마감일 (YYYY-MM-DD)
    "url": "",         # 공고 링크
}
