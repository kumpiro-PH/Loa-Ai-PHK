import os
import re
from collections import Counter
from datetime import datetime
from itertools import combinations

import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

# ==========================================
# 1. PAGE CONFIG & CUSTOM CSS (Sky Blue Theme)
# ==========================================
st.set_page_config(
    page_title="Lao AI Professional v4.5",
    page_icon="🧠",
    layout="centered",
)

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Sarabun:wght@400;600;700;800&display=swap');

    html, body, [class*="css"] {
        font-family: 'Sarabun', sans-serif;
    }

    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}

    .grid-container {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(80px, 1fr));
        gap: 10px;
        margin-top: 15px;
        margin-bottom: 15px;
    }

    .stat-card {
        background: linear-gradient(135deg, #ffffff 0%, #f0f9ff 100%);
        border: 1px solid #bae6fd;
        border-top: 4px solid #0284c7;
        border-radius: 12px;
        padding: 12px 6px;
        text-align: center;
        box-shadow: 0 2px 6px rgba(2, 132, 199, 0.08);
    }
    .stat-num {
        font-size: 26px;
        font-weight: 800;
        color: #0c4a6e;
        line-height: 1.2;
    }
    .stat-count {
        font-size: 12px;
        font-weight: 600;
        color: #0369a1;
        background-color: #e0f2fe;
        padding: 2px 8px;
        border-radius: 12px;
        display: inline-block;
        margin-top: 6px;
    }

    .pair-box {
        background-color: #f0f9ff;
        border-left: 4px solid #0284c7;
        border-radius: 8px;
        padding: 12px 15px;
        margin-top: 10px;
        margin-bottom: 15px;
    }
    .pair-title {
        font-weight: 700;
        color: #0369a1;
        margin-bottom: 8px;
        font-size: 15px;
    }
    .badge {
        display: inline-block;
        background-color: #ffffff;
        border: 1px solid #7dd3fc;
        border-radius: 6px;
        padding: 4px 8px;
        margin: 3px;
        font-weight: 600;
        color: #0c4a6e;
        font-size: 13px;
        box-shadow: 0 1px 2px rgba(0,0,0,0.03);
    }
    .badge-highlight {
        background-color: #0284c7;
        border-color: #0369a1;
        color: #ffffff;
    }
</style>
""", unsafe_allow_html=True)

VERSION = "4.5 LATEST ROW FIX + WEB SYNC + SIDEBAR LIVE UPDATE"
LOTTO_SYNC_URL = "https://lotto.thaiorc.com/lao/lottery.php"

# ใช้ path ของโฟลเดอร์ app.py โดยตรง เพื่อให้ Streamlit Cloud อ่านไฟล์ใน Repository ได้
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FILE_MAIN = os.path.join(BASE_DIR, "history_lao.csv")
CSV_FILE_BY_DAY = {
    "Monday": os.path.join(BASE_DIR, "history_lao_mon.csv"),
    "Tuesday": os.path.join(BASE_DIR, "history_lao_tue.csv"),
    "Wednesday": os.path.join(BASE_DIR, "history_lao_wed.csv"),
    "Thursday": os.path.join(BASE_DIR, "history_lao_thu.csv"),
    "Friday": os.path.join(BASE_DIR, "history_lao_fri.csv"),
}

DAY_MAP = {
    "Monday": "mon",
    "Tuesday": "tue",
    "Wednesday": "wed",
    "Thursday": "thu",
    "Friday": "fri",
    "Saturday": "sat",
    "Sunday": "sun",
}

DAILY_NUMBERS = {
    "Monday": "940627",
    "Tuesday": "017562",
    "Wednesday": "394517",
    "Thursday": "643951",
    "Friday": "974516",
    "Saturday": "820739",
    "Sunday": "470076",
}


# ==========================================
# 2. ฟังก์ชันจัดการ CSV, ซิงก์เว็บ และ สูตรคำนวณ (1-15)
# ==========================================
def parse_draw_date(value):
    """แปลงวันที่ DD/MM/YYYY หรือ YYYY-MM-DD รองรับ พ.ศ. และ ค.ศ."""
    raw = str(value).strip()
    if not raw or raw.lower() in ("nan", "none", "nat", "-"):
        return None
    # ดึงเฉพาะรูปแบบวันที่หากมีข้อความอื่นปน
    m = re.search(r"(\d{1,4}[/-]\d{1,2}[/-]\d{1,4})", raw)
    if m:
        raw = m.group(1)
    parsed = None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            parsed = datetime.strptime(raw, fmt)
            break
        except ValueError:
            continue
    if parsed is None:
        return None
    if parsed.year >= 2400:
        parsed = parsed.replace(year=parsed.year - 543)
    return parsed


def sort_history_by_date(df, newest_first=True):
    """เรียงประวัติตามวันที่จริง โดยรักษาสัดส่วนแถวที่ไม่มีวันที่ให้เสถียร"""
    if df is None or df.empty:
        return df.copy() if df is not None else pd.DataFrame()
    if "date" not in df.columns:
        return df.copy().reset_index(drop=True)

    result = df.copy()
    parsed_dates = result["date"].apply(parse_draw_date)
    if parsed_dates.notna().sum() == 0:
        return result.reset_index(drop=True)

    result["_parsed_date"] = parsed_dates
    result = result.sort_values(
        "_parsed_date", ascending=not newest_first, na_position="last", kind="stable"
    )
    return result.drop(columns=["_parsed_date"]).reset_index(drop=True)


def load_csv_data(filename):
    """อ่าน CSV แบบมี header และแบบ history_lao.csv ที่ไม่มี header"""
    standard_columns = ["date", "special", "first_prize", "top_3", "bottom_2"]
    if not os.path.exists(filename):
        return pd.DataFrame(columns=standard_columns)
    try:
        raw = pd.read_csv(filename, dtype=str, keep_default_na=False, header=None)
        if raw.empty:
            return pd.DataFrame(columns=standard_columns)
        first_row = [str(v).strip().lower() for v in raw.iloc[0].tolist()]
        known_headers = set(standard_columns)
        if any(value in known_headers for value in first_row):
            df = pd.read_csv(filename, dtype=str, keep_default_na=False)
            df.columns = [str(c).strip().lower() for c in df.columns]
        else:
            if raw.shape[1] == 2:
                raw.columns = ["special", "first_prize"]
            elif raw.shape[1] == 3 and raw.iloc[:, 2].astype(str).str.strip().eq("").all():
                raw = raw.iloc[:, :2].copy()
                raw.columns = ["special", "first_prize"]
            elif raw.shape[1] == 5:
                raw.columns = standard_columns
            else:
                st.error(
                    f"รูปแบบ CSV ไม่รองรับ: {os.path.basename(filename)} "
                    f"มี {raw.shape[1]} คอลัมน์ (รองรับ 2 คอลัมน์ หรือ 3 คอลัมน์ที่คอลัมน์สุดท้ายว่าง)"
                )
                return pd.DataFrame(columns=standard_columns)
            df = raw

        for col in standard_columns:
            if col not in df.columns:
                df[col] = ""
        df = df[standard_columns + [c for c in df.columns if c not in standard_columns]]
        df["date"] = df["date"].astype(str).str.strip()
        df["special"] = df["special"].astype(str).str.strip()
        df["first_prize"] = df["first_prize"].astype(str).str.strip()
        df["top_3"] = df["top_3"].astype(str).str.strip()
        df["bottom_2"] = df["bottom_2"].astype(str).str.strip()

        has_valid_dates = df["date"].apply(parse_draw_date).notna().any()
        if has_valid_dates:
            return sort_history_by_date(df, newest_first=True)
        return df.iloc[::-1].reset_index(drop=True)
    except Exception as exc:
        st.error(f"ไม่สามารถอ่านไฟล์ {os.path.basename(filename)}: {exc}")
        return pd.DataFrame(columns=standard_columns)


def save_history_upsert(new_row):
    """บันทึกงวดใหม่ไว้บนสุดเสมอ และอัปเดตหากวันที่ซ้ำ"""
    current = load_csv_data(CSV_FILE_MAIN)
    new_date = str(new_row.iloc[0]["date"]).strip()
    if not current.empty and "date" in current.columns and new_date:
        current = current[current["date"].astype(str).str.strip() != new_date]
    # วางงวดใหม่ล่าสุดไว้บนสุดก่อน แล้วค่อยเรียงตามวันที่
    combined = pd.concat([new_row, current], ignore_index=True)
    combined = sort_history_by_date(combined, newest_first=True)
    combined.to_csv(CSV_FILE_MAIN, index=False, encoding="utf-8")


def load_specific_day_history(day_en):
    """อ่านประวัติจาก CSV ประจำวันโดยตรง"""
    filename = CSV_FILE_BY_DAY.get(day_en)
    if not filename:
        return pd.DataFrame(columns=["date", "special", "first_prize", "top_3", "bottom_2"])
    return load_csv_data(filename)


def fetch_latest_lao_from_web(url: str = LOTTO_SYNC_URL) -> dict:
    """ดึงข้อมูลเบื้องต้นจากหน้าเว็บ เพื่อนำมาตรวจสอบก่อนบันทึก"""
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

    date_match = re.search(r"\b(\d{1,2}/\d{1,2}/\d{4})\b", full_text)
    found_date = date_match.group(1) if date_match else ""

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
        "six_candidates": six_digit_candidates[:6],
    }


def formula5(number):
    digits = [int(x) for x in number]
    score = Counter()
    counter = Counter(digits)
    for digit, count in counter.items():
        score[digit] += count * 5
    for i in range(len(digits) - 1):
        score[(digits[i] + digits[i + 1]) % 10] += 2
    for i in range(len(digits) - 1):
        score[(digits[i] * digits[i + 1]) % 10] += 2
    for i in range(len(digits) - 1):
        score[abs(digits[i] - digits[i + 1])] += 1
    ranking = sorted(score.items(), key=lambda x: (-x[1], x[0]))
    return "".join(str(digit) for digit, _ in ranking[:4]).zfill(4)


def formula1(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    value = ((a + b + c) * (d + e + f) + (a * f) + (c * e)) % 10000
    res = f"{value:04d}"
    return formula5(number) if res == "0000" else res


def formula2(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    return f"{((a * b) + (c * d) + (e * f)) % 10000:04d}"


def formula3(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    return f"{((a + b + c + d + e + f) * 111) % 10000:04d}"


def formula4(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    value = ((a + b + c) * (d + e + f)) % 10000
    res = f"{value:04d}"
    return formula5(number) if res == "0000" else res


def formula6(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    return f"{((a + c + e) * (b + d + f)) % 10000:04d}"


def formula7(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    return f"{((a * 10 + b) + (e * 10 + f)) % 10000:04d}"


def formula8(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    return f"{((a + b + c + d + e + f) * 123) % 10000:04d}"


def formula9(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    return f"{abs((a * 100 + b * 10 + c) - (d * 100 + e * 10 + f)) % 10000:04d}"


def formula10(number):
    a, b, c, d, e, f = [int(x) for x in number[:6]]
    return f"{((a * f) + (b * e) + (c * d)) % 10000:04d}"


def formula11(number):
    digits = [int(x) for x in number]
    results = []
    for i in range(len(digits)):
        for j in range(i + 1, len(digits)):
            results.append(f"{(digits[i] * digits[j]) % 100:02d}")
    counter = Counter(results)
    ranking = sorted(counter.items(), key=lambda x: (-x[1], int(x[0])))
    if not ranking:
        return "0000"
    if len(ranking) == 1:
        return ranking[0][0] * 2
    return ranking[0][0] + ranking[1][0]


def formula12(number):
    num_list = [int(x) for x in number]
    d, e = num_list[3], num_list[4]
    base = (d + e) % 10
    return f"{base}{(base + 1) % 10}{(base + 2) % 10}{(base + 3) % 10}"


def formula13(number):
    num_list = [int(x) for x in number]
    a, c, f = num_list[0], num_list[2], num_list[5]
    return f"{((a + c + f) * 9) % 10000:04d}"


def formula14(number):
    f = int(number[5])
    return f"{f}{f}{(f + 1) % 10}{(f + 1) % 10}"


def formula_neighbor(number):
    num_list = [int(x) for x in number]
    pos4, pos6 = num_list[3], num_list[5]
    res_front = (pos6 - 1) % 10
    res_back_start = (pos4 + 2) % 10
    return f"{res_front}{res_back_start}{(res_back_start + 1) % 10}{(res_back_start + 2) % 10}"


formulas = [
    ("Formula 1", formula1), ("Formula 2", formula2), ("Formula 3", formula3),
    ("Formula 4", formula4), ("Formula 5", formula5), ("Formula 6", formula6),
    ("Formula 7", formula7), ("Formula 8", formula8), ("Formula 9", formula9),
    ("Formula 10", formula10), ("Formula 11", formula11), ("Formula 12", formula12),
    ("Formula 13", formula13), ("Formula 14", formula14), ("Formula Neighbor", formula_neighbor),
]


def calculate_formula_frequency(formula_outputs, top_n=6):
    counter = Counter()
    for result in formula_outputs.values():
        number = str(result).strip()
        if len(number) >= 4 and number.isdigit():
            counter.update(number)
    ranking = sorted(counter.items(), key=lambda item: (-item[1], int(item[0])))
    return counter, ranking[:top_n]


# ==========================================
# 3. SIDEBAR NAVIGATION
# ==========================================
st.sidebar.markdown("### เลือกเมนูการใช้งาน")
menu = st.sidebar.selectbox(
    "",
    [
        "1. อัปเดตผลรางวัล",
        "2. แสดงประวัติ (History)",
        "3. ลบข้อมูลงวดล่าสุด",
        "4. Formula Ranking (จัดอันดับสูตร)",
        "5. Forward Prediction (ทำนายงวดถัดไป)",
    ],
    label_visibility="collapsed",
)


# ==========================================
# 4. MAIN CONTENT
# ==========================================
df_history = load_csv_data(CSV_FILE_MAIN)

if menu == "1. อัปเดตผลรางวัล":
    st.title("🧠 Lao AI Professional")
    st.markdown("### 📝 อัปเดตผลรางวัลหวยลาวใหม่")

    if "synced_preview" not in st.session_state:
        st.session_state["synced_preview"] = None

    col_sync1, col_sync2 = st.columns([3, 1])
    with col_sync1:
        sync_clicked = st.button(
            "🔄 Sync ข้อมูลล่าสุดจาก lotto.thaiorc.com",
            use_container_width=True,
        )
    with col_sync2:
        clear_clicked = st.button("ล้างค่า", use_container_width=True)

    if clear_clicked:
        st.session_state["synced_preview"] = None
        st.rerun()

    if sync_clicked:
        try:
            with st.spinner("กำลัง Sync ข้อมูลจากเว็บไซต์..."):
                st.session_state["synced_preview"] = fetch_latest_lao_from_web()
        except Exception as exc:
            st.error(f"Sync ข้อมูลไม่สำเร็จ: {exc}")

    preview = st.session_state.get("synced_preview")
    prefill_date = preview["date"] if preview and preview.get("date") else ""
    prefill_6d = preview["special"] if preview and preview.get("special") else ""

    if preview:
        candidates_text = ", ".join(preview.get("six_candidates") or []) or "-"
        st.info(
            f"พบข้อมูลเบื้องต้นจากเว็บ — วันที่: `{prefill_date or 'ไม่พบ/กรอกเอง'}` | "
            f"เลข 6 หลักที่ดึงได้: `{prefill_6d or 'ไม่พบ/กรอกเอง'}` | "
            f"เลข 6 หลักทั้งหมดที่เจอ: `{candidates_text}` "
            f"(กรุณาตรวจสอบความถูกต้องก่อนบันทึก)"
        )

    with st.form("update_form"):
        input_date = st.text_input(
            "ใส่วันที่ (DD/MM/YYYY เช่น 16/11/2569)",
            value=prefill_date,
        )
        input_6d = st.text_input(
            "เลขฐาน / รางวัล 6 หลัก:",
            value=prefill_6d,
        )
        submitted = st.form_submit_button("บันทึกผลรางวัล")

        if submitted:
            clean_6d = input_6d.strip()
            if len(clean_6d) >= 6 and clean_6d.isdigit():
                val_6d = clean_6d[:6]
                val_4d = clean_6d[-4:]
                val_3d = clean_6d[-3:]
                val_2d = clean_6d[-2:]

                new_row = pd.DataFrame([{
                    "date": input_date.strip(),
                    "special": val_6d,
                    "first_prize": val_4d,
                    "top_3": val_3d,
                    "bottom_2": val_2d,
                }])

                parsed_input_date = parse_draw_date(input_date)
                if parsed_input_date is None:
                    st.error("รูปแบบวันที่ไม่ถูกต้อง กรุณาใช้ DD/MM/YYYY เช่น 16/11/2569")
                else:
                    save_history_upsert(new_row)
                    st.session_state["synced_preview"] = None
                    st.success(f"✅ บันทึก/อัปเดตข้อมูลลงในไฟล์ `{CSV_FILE_MAIN}` เรียบร้อยแล้ว!")
                    st.rerun()
            else:
                st.error("กรุณากรอกตัวเลขอย่างน้อย 6 หลักขึ้นไป")

elif menu == "2. แสดงประวัติ (History)":
    st.title("🧠 Lao AI Professional")
    st.markdown("### 📂 แสดงประวัติข้อมูลสถิติย้อนหลัง (history_lao.csv)")
    if df_history is not None and not df_history.empty:
        st.dataframe(df_history, use_container_width=True)
    else:
        st.warning("⚠️ ยังไม่พบข้อมูลประวัติ CSV")

elif menu == "3. ลบข้อมูลงวดล่าสุด":
    st.title("🧠 Lao AI Professional")
    st.markdown("### 🗑️ ลบข้อมูลงวดล่าสุดออกจากระบบ")
    if df_history is not None and not df_history.empty:
        df_sorted = sort_history_by_date(df_history, newest_first=True)
        latest_info = df_sorted.iloc[0].to_dict()
        st.write("ข้อมูลงวดล่าสุด (แถวบนสุดที่จะถูกลบ):")
        st.dataframe(df_sorted.head(1), use_container_width=True, hide_index=True)
        if st.button("❌ ยืนยันลบข้อมูลงวดล่าสุด", type="primary"):
            df_updated = df_sorted.iloc[1:].reset_index(drop=True)
            df_updated.to_csv(CSV_FILE_MAIN, index=False, encoding="utf-8")
            st.success(
                f"ลบงวดล่าสุด (วันที่: {latest_info.get('date') or '-'}, "
                f"เลขฐาน: {latest_info.get('special', '-')}) เรียบร้อยแล้ว!"
            )
            st.rerun()
    else:
        st.warning("ไม่มีข้อมูลให้ลบ")

elif menu == "4. Formula Ranking (จัดอันดับสูตร)":
    st.title("🧠 Lao AI Professional")
    st.markdown("### 🏆 Formula Ranking — Backtest + Frequency")
    if df_history is not None and not df_history.empty and "special" in df_history.columns:
        has_valid_dates = (
            df_history["date"].apply(parse_draw_date).notna().any()
            if "date" in df_history.columns else False
        )
        if has_valid_dates:
            history_asc = sort_history_by_date(df_history, newest_first=False)
        else:
            history_asc = df_history.iloc[::-1].reset_index(drop=True)

        valid_rows = []
        for _, row in history_asc.iterrows():
            base = str(row.get("special", "")).strip()
            actual = str(row.get("first_prize", "")).strip()
            if base.isdigit() and len(base) >= 6 and actual.isdigit() and len(actual) >= 4:
                valid_rows.append((base[:6], actual[-4:]))

        if len(valid_rows) < 2:
            st.warning("ต้องมีข้อมูลอย่างน้อย 2 งวด และมี special 6 หลักกับ first_prize 4 หลัก เพื่อทดสอบสูตรย้อนหลัง")
        else:
            ranking_rows = []
            tests = len(valid_rows) - 1
            for name, func in formulas:
                exact_hits = 0
                digit_hits = 0
                digit_slots = 0
                successful_tests = 0
                output_frequency = Counter()
                for index in range(tests):
                    base_number = valid_rows[index][0]
                    actual_next = valid_rows[index + 1][1]
                    try:
                        predicted = str(func(base_number)).strip()
                        if not predicted.isdigit():
                            continue
                        predicted = predicted.zfill(4)[-4:]
                        successful_tests += 1
                        exact_hits += int(predicted == actual_next)
                        predicted_count = Counter(predicted)
                        actual_count = Counter(actual_next)
                        digit_hits += sum((predicted_count & actual_count).values())
                        digit_slots += 4
                        output_frequency.update(predicted)
                    except Exception:
                        continue

                exact_rate = exact_hits / successful_tests * 100 if successful_tests else 0.0
                frequency_rate = digit_hits / digit_slots * 100 if digit_slots else 0.0
                hybrid_score = exact_rate * 0.70 + frequency_rate * 0.30
                common_digits = ", ".join(
                    f"{digit} ({count})"
                    for digit, count in output_frequency.most_common(3)
                ) or "-"
                ranking_rows.append({
                    "สูตร": name,
                    "ทดสอบสำเร็จ (งวด)": successful_tests,
                    "ตรง 4 หลัก": exact_hits,
                    "Exact Rate (%)": round(exact_rate, 2),
                    "เลขตรงไม่สนตำแหน่ง": digit_hits,
                    "Frequency Rate (%)": round(frequency_rate, 2),
                    "Hybrid Score": round(hybrid_score, 2),
                    "เลขที่สูตรสร้างบ่อย": common_digits,
                })

            result_df = pd.DataFrame(ranking_rows).sort_values(
                ["Hybrid Score", "Exact Rate (%)", "Frequency Rate (%)"],
                ascending=False,
            ).reset_index(drop=True)
            result_df.insert(0, "อันดับ", range(1, len(result_df) + 1))
            st.caption(
                "Backtest: ใช้ special ของงวดก่อนหน้าเป็นฐาน แล้วเทียบผล 4 หลักกับ "
                "first_prize ของงวดถัดไป | Hybrid Score = Exact Rate 70% + "
                "Frequency Rate 30% (นับเลขตรงโดยไม่สนตำแหน่งและคำนึงถึงเลขซ้ำ)"
            )
            st.dataframe(result_df, use_container_width=True, hide_index=True)
            st.info(
                f"ใช้ข้อมูล {len(valid_rows)} งวด ทดสอบย้อนหลัง {tests} ช่วง "
                "โดยไม่ใช้ผลรางวัลของงวดเป้าหมายเป็นฐานคำนวณ"
            )
    else:
        st.warning("ยังไม่มีข้อมูลสำหรับจัดอันดับสูตร")

elif menu == "5. Forward Prediction (ทำนายงวดถัดไป)":
    st.title("🧠 Lao AI Professional")
    st.markdown("### 🔮 Forward Prediction (คำนวณผสานสถิติ 3 แหล่งข้อมูล)")

    day_selected = st.selectbox(
        "เลือกวันของงวดถัดไป / วันที่ต้องการวิเคราะห์",
        ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    )

    latest_all = "000000"
    history_sorted = sort_history_by_date(df_history, newest_first=True)
    if history_sorted is not None and not history_sorted.empty and "special" in history_sorted.columns:
        for val in history_sorted["special"].tolist():
            v_str = str(val).strip()
            if v_str.isdigit() and len(v_str) >= 6:
                latest_all = v_str[:6]
                break

    df_day_specific = load_specific_day_history(day_selected)
    latest_day = latest_all
    if df_day_specific is not None and not df_day_specific.empty and "special" in df_day_specific.columns:
        for val in df_day_specific["special"].tolist():
            v_str = str(val).strip()
            if v_str.isdigit() and len(v_str) >= 6:
                latest_day = v_str[:6]
                break

    col_a, col_b = st.columns(2)
    with col_a:
        st.info(
            f"📊 **งวดรวมล่าสุด (`history_lao.csv`)**\n\n"
            f"เลขฐาน 6 หลัก: `{latest_all}`\n\n"
            f"3 ตัว/4 ตัว: `{latest_all[-3:]}` / `{latest_all[-4:]}`"
        )
    with col_b:
        st.success(
            f"📌 **งวดประจำวัน {day_selected} ล่าสุด**\n\n"
            f"เลขฐาน 6 หลัก: `{latest_day}`\n\n"
            f"3 ตัว/4 ตัว: `{latest_day[-3:]}` / `{latest_day[-4:]}`"
        )

    daily_6 = DAILY_NUMBERS.get(day_selected, "000000")
    st.write(f"🎯 **ชุดเลขประจำวัน ({day_selected}):** `{daily_6}`")

    display_count = st.radio("เลือกจำนวนตัวเลขความถี่สูงสุดที่ต้องการแสดง:", [5, 6], index=1, horizontal=True)

    if st.button("🚀 ประมวลผลทำนายเลข (ผสาน 3 ส่วน)", type="primary", use_container_width=True):
        if day_selected == "Saturday":
            st.warning("⚠️ [AI WARNING] วันเสาร์มีสถิติการออกเลขเบิ้ลหรือหามสูง แนะนำให้ระวังเป็นพิเศษ!")

        outputs_all = {}
        outputs_day = {}

        for name, func in formulas:
            try:
                res_a = str(func(latest_all)).strip()
                if res_a.isdigit():
                    outputs_all[name] = res_a.zfill(4)[-4:]
                res_d = str(func(latest_day)).strip()
                if res_d.isdigit():
                    outputs_day[name] = res_d.zfill(4)[-4:]
            except Exception:
                pass

        digit_scores = {str(i): 0.0 for i in range(10)}

        for d in daily_6:
            digit_scores[d] += 2.0

        counter_all, _ = calculate_formula_frequency(outputs_all, top_n=10)
        for digit_char, count in counter_all.items():
            for d in digit_char:
                digit_scores[d] += float(count) * 0.3

        counter_day, _ = calculate_formula_frequency(outputs_day, top_n=10)
        for digit_char, count in counter_day.items():
            for d in digit_char:
                digit_scores[d] += float(count) * 0.3

        sorted_digits = sorted(digit_scores.keys(), key=lambda k: digit_scores[k], reverse=True)
        top_digits_merged = [(d, digit_scores[d]) for d in sorted_digits[:display_count]]
        digits_only = [item[0] for item in top_digits_merged]

        st.markdown(f"### 📊 ผลลัพธ์เลขเด่นผสาน 3 ส่วน ({day_selected})")

        if top_digits_merged:
            html_parts = ['<div class="grid-container">']
            for num, score in top_digits_merged:
                html_parts.append(
                    f'<div class="stat-card"><div class="stat-num">{num}</div>'
                    f'<div class="stat-count">{score:.1f} แต้ม</div></div>'
                )
            html_parts.append("</div>")
            st.markdown("".join(html_parts), unsafe_allow_html=True)

        if len(digits_only) >= 3:
            st.markdown("---")
            st.markdown("### 🎯 ชุดจับคู่เลขเด่น (จากผลการวิเคราะห์ผสาน)")

            pairs_2d = [f"{a}{b}" for a, b in combinations(digits_only, 2)]
            pairs_3d = [f"{a}{b}{c}" for a, b, c in combinations(digits_only, 3)]

            top_3_straight = "".join(digits_only[:3])
            top_2_straight = "".join(digits_only[:2])

            st.markdown(f"""
            <div class="pair-box" style="border-left-color: #0284c7; background-color: #e0f2fe;">
                <div class="pair-title">🔹 ชุดเน้นพิเศษ (Top Pick จากอันดับ 1-3)</div>
                <span class="badge badge-highlight">3 ตัว: {top_3_straight}</span>
                <span class="badge badge-highlight">2 ตัว: {top_2_straight}</span>
            </div>
            """, unsafe_allow_html=True)

            badges_2d = "".join([f'<span class="badge">{p}</span>' for p in pairs_2d])
            st.markdown(f"""
            <div class="pair-box">
                <div class="pair-title">🎲 ชุด 2 ตัวจับคู่วิน ({len(pairs_2d)} ชุด)</div>
                {badges_2d}
            </div>
            """, unsafe_allow_html=True)

            badges_3d = "".join([f'<span class="badge">{p}</span>' for p in pairs_3d])
            st.markdown(f"""
            <div class="pair-box">
                <div class="pair-title">🎲 ชุด 3 ตัวจับคู่วิน ({len(pairs_3d)} ชุด)</div>
                {badges_3d}
            </div>
            """, unsafe_allow_html=True)

# ==========================================
# 5. SIDEBAR CSV STATUS (อัปเดตล่าสุดหลังประมวลผลหน้าหลัก)
# ==========================================
df_history_sidebar = load_csv_data(CSV_FILE_MAIN)
latest_sidebar_row = df_history_sidebar.iloc[0] if not df_history_sidebar.empty else None
latest_sidebar_num = latest_sidebar_row["special"] if latest_sidebar_row is not None else "-"
latest_sidebar_date = (
    latest_sidebar_row["date"]
    if (latest_sidebar_row is not None and str(latest_sidebar_row["date"]).strip())
    else "ไม่มีวันที่"
)

with st.sidebar.expander("ตรวจสอบฐานข้อมูล CSV", expanded=True):
    st.write(f"Version: `{VERSION}`")
    st.write(f"Main CSV: {'พบ' if os.path.exists(CSV_FILE_MAIN) else 'ไม่พบ'}")
    st.write(f"จำนวนงวดรวม: **{len(df_history_sidebar)}**")
    st.write(f"งวดรวมล่าสุด: `{latest_sidebar_num}` ({latest_sidebar_date})")
    for _day, _path in CSV_FILE_BY_DAY.items():
        _df_check = load_csv_data(_path)
        st.write(f"{_day}: {'พบ' if os.path.exists(_path) else 'ไม่พบ'} ({len(_df_check)} งวด)")
    if st.button("🔄 รีเฟรชสถานะ CSV", use_container_width=True):
        st.rerun()
