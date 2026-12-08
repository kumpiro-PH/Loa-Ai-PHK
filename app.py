import re
import requests
from bs4 import BeautifulSoup

LOTTO_URL = "https://lotto.thaiorc.com/lao/lottery.php"


def fetch_latest_lao_from_web(url: str = LOTTO_URL) -> dict:
    """ดึงข้อมูลล่าสุดจากหน้าเว็บเบื้องต้น เพื่อนำมาตรวจสอบก่อนบันทึก"""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    }
    resp = requests.get(url, headers=headers, timeout=10)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    text_lines = [
        line.strip() for line in soup.get_text("\n").splitlines() if line.strip()
    ]
    full_text = "\n".join(text_lines)

    # ค้นหารูปแบบวันที่ DD/MM/YYYY หรือ DD/MM/BBBB (ถ้ามี)
    date_match = re.search(r"\b(\d{1,2}/\d{1,2}/\d{4})\b", full_text)
    found_date = date_match.group(1) if date_match else ""

    # ค้นหาเลข 6 หลักและ 4 หลักจากข้อความบนหน้าเว็บ (ต้องตรวจทานก่อนบันทึก)
    six_digit_candidates = re.findall(r"(?<!\d)(\d{6})(?!\d)", full_text)
    four_digit_candidates = re.findall(r"(?<!\d)(\d{4})(?!\d)", full_text)

    special_6d = six_digit_candidates[0] if six_digit_candidates else ""
    first_4d = special_6d[-4:] if special_6d else (
        four_digit_candidates[0] if four_digit_candidates else ""
    )

    return {
        "date": found_date,
        "special": special_6d,
        "first_prize": first_4d,
        "sample_lines": text_lines[:40],
    }
