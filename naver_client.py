# ==========================================
# 종목 코드 검증
# ==========================================

import re

def normalize_code(code):

    code = str(code or "").strip().upper()

    # 숫자 또는 영문 대문자 조합 6자리 허용
    if not re.fullmatch(r"[0-9A-Z]{6}", code):
        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    if code == "000000":
        raise ValueError(
            f"잘못된 종목 코드: {code}"
        )

    return code
