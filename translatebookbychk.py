import streamlit as st
import fitz  # PyMuPDF
import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold, GenerationConfig
from PIL import Image
import io
import time
import markdown
import re
import os
import pickle
import gc
import math

# --- 1. การตั้งค่าเริ่มต้น และ Session State ---
keys_to_init = {
    'processed_data': {},  # {page_idx: {'ai_text': '', 'user_text': ''}}
    'page_idx': 0,
    'is_running': False,
    'stop_clicked': False,
    'exhausted_models': {},
    'current_active_model': None,
    'flash_models_list': [],
    'pdf_bytes': None,
    'pdf_name': "",
    'selected_pages': [],
    'show_reset_confirm': False,
    'settings_changed_alert': False,
    'last_settings': {},
    'show_start_popup': False,
    'estimated_tokens_used': 0,
    'status_mode': 'blue',
    'user_api_key': "",

    # --- ตัวแปรสำหรับหน้าจอเลือกหน้า ---
    'customizer_page': 0,

    # --- ตัวแปรสำหรับตั้งค่าการแปลและ Glossary ---
    'use_custom_prompt': False,
    'custom_prompt_text': "",
    'glossary_text': "",
    'skip_deeper_discussion': False,

    # --- ตัวแปรสำหรับระบบดาวน์โหลด PDF ---
    'compiled_pdf_bytes': None,
    'compiled_pdf_size_mb': 0.0
}

for k, v in keys_to_init.items():
    if k not in st.session_state:
        st.session_state[k] = v

st.set_page_config(page_title="BookTranslate Pro 📖 (Side-by-Side)", layout="wide")

# --- 2. Custom CSS: สไตล์การอ่านหนังสือแปลแบบสะอาดตา อ่านต่อเนื่องไม่ล้าสายตา ---
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Sarabun:wght@300;400;500;600;700&display=swap');

    html, body, [class*="st-"] {
        font-family: 'Sarabun', sans-serif !important;
    }

    .stApp { background-color: #F8FAFC; }
    .main-header { font-size: 2.0rem; font-weight: 800; color: #0F172A; margin-bottom: 0.4rem; letter-spacing: -0.5px; }
    .sub-badge { display: inline-block; background: #DBEAFE; color: #1E40AF; padding: 4px 12px; border-radius: 99px; font-weight: 700; font-size: 0.9rem; margin-bottom: 1rem; }
    .stButton>button { border-radius: 8px; transition: all 0.2s; font-weight: 600; font-family: 'Sarabun', sans-serif !important; }
    .stButton>button:hover { transform: translateY(-1px); box-shadow: 0 4px 12px rgba(0,0,0,0.08); }

    .book-box {
        border: 1px solid #CBD5E1;
        border-radius: 14px;
        padding: 22px 26px;
        background: #FFFFFF;
        font-size: 17px;
        line-height: 1.8;
        color: #1E293B;
        box-shadow: 0 4px 16px -2px rgba(0, 0, 0, 0.04);
    }

    .book-box h1, .book-box h2, .book-box h3 {
        color: #0F172A;
        font-weight: 700;
        border-bottom: 1.5px solid #E2E8F0;
        padding-bottom: 4px;
        margin-top: 12px;
        margin-bottom: 10px;
    }

    .book-box p {
        margin-bottom: 12px;
        text-align: left;
    }

    .book-box blockquote {
        background-color: #F1F5F9;
        border-left: 4px solid #2563EB;
        padding: 10px 14px;
        margin: 12px 0;
        border-radius: 0 8px 8px 0;
        color: #334155;
        font-size: 0.95em;
    }

    .book-box ul, .book-box ol {
        margin-top: 6px;
        margin-bottom: 12px;
        padding-left: 1.5rem;
    }
    .book-box li { margin-bottom: 6px; }

    .book-box table {
        width: 100%;
        border-collapse: collapse;
        margin: 12px 0;
        font-size: 15.5px;
    }
    .book-box th {
        background-color: #F1F5F9;
        padding: 8px 10px;
        border: 1px solid #CBD5E1;
        color: #0F172A;
        text-align: left;
    }
    .book-box td {
        padding: 8px 10px;
        border: 1px solid #E2E8F0;
    }

    .box-figure {
        background-color: #EFF6FF;
        border-left: 4px solid #2563EB;
        padding: 8px 12px;
        margin: 10px 0;
        border-radius: 0 6px 6px 0;
        font-size: 0.96em;
    }
    .box-note {
        background-color: #FFFBEB;
        border-left: 4px solid #D97706;
        padding: 8px 12px;
        margin: 10px 0;
        border-radius: 0 6px 6px 0;
        font-size: 0.94em;
    }

    .status-blue { background: #EBF8FF; border-left: 5px solid #3182CE; color: #2B6CB0; padding: 14px; border-radius: 10px; margin-bottom: 15px; }
    .status-yellow { background: #FFFFF0; border-left: 5px solid #D69E2E; color: #B7791F; padding: 14px; border-radius: 10px; margin-bottom: 15px; }
    .status-red { background: #FFF5F5; border-left: 5px solid #E53E3E; color: #C53030; padding: 14px; border-radius: 10px; margin-bottom: 15px; }
</style>
""", unsafe_allow_html=True)

# --- 3. ฟังก์ชันจัดการไฟล์, ดึงบริบทข้ามหน้า และคำนวณฟอนต์สำหรับหนังสือแปล ---

WORKSPACE_META_FILE = "autosave_booktrans_meta.pkl"
WORKSPACE_PDF_FILE = "autosave_booktrans_source.pdf"

DEFAULT_GLOSSARY = """- คงคำศัพท์เฉพาะทางภาษาอังกฤษไว้ตามต้นฉบับ หรือวงเล็บกำกับในครั้งแรก เพื่อให้สื่อความหมายตรงตามผู้เขียน 100% ห้ามแปลเป็นภาษาไทยที่ฟังดูแปลกหรือคลาดเคลื่อน
- ตัวอย่างคำศัพท์ที่ควรคงรูปอังกฤษไว้ (หรือทับศัพท์อย่างสม่ำเสมอทั้งเล่ม):
  * Price Action, Always In Long / Always In Short, Trend Bar, Doji, Signal Bar, Entry Bar, Follow-through Bar
  * Breakout, Breakout Pullback, Failed Breakout, Pullback, High 1 / High 2 (H1/H2), Low 1 / Low 2 (L1/L2)
  * Spike and Channel, Tight Trading Range, Broad Channel, Micro Channel, Barbwire, Climax, Vacuum, Wedge, Measured Move, Trader's Equation
  * Accumulation, Distribution, Spring, Upthrust (UTAD), Creek, Ice, SOS, SOW, BUEC, LPS, LPSY, Shakeout
  * Volume Profile, Value Area (VAH/VAL), VPOC, HVN, LVN, VWAP, Order Flow, Footprint, Delta, Absorption, Initiative
  * Scalp, Swing Trade, Stop Order, Limit Order, Risk/Reward, Tick, Pip, EMA 20"""


def save_workspace(save_pdf_binary=False):
    if save_pdf_binary and st.session_state.pdf_bytes:
        try:
            with open(WORKSPACE_PDF_FILE, "wb") as f_pdf:
                f_pdf.write(st.session_state.pdf_bytes)
        except Exception:
            pass

    clean_processed = {}
    for k, v in st.session_state.processed_data.items():
        clean_processed[k] = {
            "ai_text": v.get("ai_text", ""),
            "user_text": v.get("user_text", "")
        }

    data_to_save = {
        'pdf_name': st.session_state.pdf_name,
        'processed_data': clean_processed,
        'selected_pages': st.session_state.selected_pages,
        'user_api_key': st.session_state.user_api_key,
        'custom_prompt_text': st.session_state.custom_prompt_text,
        'use_custom_prompt': st.session_state.use_custom_prompt,
        'glossary_text': st.session_state.glossary_text,
        'skip_deeper_discussion': st.session_state.skip_deeper_discussion
    }
    try:
        with open(WORKSPACE_META_FILE, "wb") as f:
            pickle.dump(data_to_save, f)
    except Exception:
        pass


def load_workspace():
    if os.path.exists(WORKSPACE_META_FILE) and os.path.exists(WORKSPACE_PDF_FILE):
        try:
            with open(WORKSPACE_PDF_FILE, "rb") as f_pdf:
                st.session_state.pdf_bytes = f_pdf.read()
            with open(WORKSPACE_META_FILE, "rb") as f:
                data = pickle.load(f)
                for k, v in data.items():
                    st.session_state[k] = v
            return True
        except Exception:
            return False
    return False


def clear_workspace():
    for path in [WORKSPACE_META_FILE, WORKSPACE_PDF_FILE]:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass


@st.cache_data(max_entries=30, show_spinner=False)
def render_page_png(pdf_bytes, page_number, dpi=120):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page = doc[page_number]
        pix = page.get_pixmap(dpi=dpi)
        img_bytes = pix.tobytes("png")
    finally:
        doc.close()
    return img_bytes


def extract_clean_page_text(doc, page_idx):
    """ดึงข้อความดิบจาก PDF เรียงตามลำดับการอ่านจริง เพื่อป้องกัน AI อ่านข้ามบรรทัด"""
    if page_idx < 0 or page_idx >= len(doc):
        return ""
    raw = doc[page_idx].get_text("text", sort=True)
    # ลดช่องว่างซ้ำซ้อนแต่คงโครงสร้างย่อหน้าไว้
    lines = [ln.rstrip() for ln in raw.split("\n")]
    return "\n".join(lines).strip()


def build_cross_page_bridge(doc, target_idx):
    """สร้างบริบทหน้าก่อนหน้าและหน้าถัดไป เพื่อให้ประโยคที่ตัดค้างข้ามหน้าแปลต่อกันได้เนียนสนิท"""
    prev_en = ""
    prev_th = ""
    next_en = ""

    if target_idx > 0:
        prev_raw = extract_clean_page_text(doc, target_idx - 1)
        prev_en = prev_raw[-650:] if len(prev_raw) > 650 else prev_raw

        if (target_idx - 1) in st.session_state.processed_data:
            p_data = st.session_state.processed_data[target_idx - 1]
            p_txt = p_data.get("user_text") or p_data.get("ai_text", "")
            if p_txt and "⚠️" not in p_txt:
                prev_th = p_txt[-450:] if len(p_txt) > 450 else p_txt

    if target_idx + 1 < len(doc):
        next_raw = extract_clean_page_text(doc, target_idx + 1)
        next_en = next_raw[:450] if len(next_raw) > 450 else next_raw

    bridge_parts = []
    if prev_en:
        bridge_parts.append(f"[ท้ายหน้าก่อนหน้า (อังกฤษ) - ใช้ดูบริบทต่อประโยคเท่านั้น ห้ามนำมาแปลซ้ำ]:\n...{prev_en}")
    if prev_th:
        bridge_parts.append(f"[คำแปลไทยช่วงท้ายหน้าก่อนหน้า - ใช้คุมโทนภาษาและคำศัพท์ให้ตรงกัน ห้ามนำมาเขียนซ้ำ]:\n...{prev_th}")
    if next_en:
        bridge_parts.append(f"[ต้นหน้าถัดไป (อังกฤษ) - ใช้ดูว่าประโยคสุดท้ายของหน้าปัจจุบันจบอย่างไรเท่านั้น ห้ามแปลเนื้อหาหน้าถัดไปล่วงหน้า]:\n{next_en}...")

    return "\n\n".join(bridge_parts) if bridge_parts else "ไม่มีบริบทหน้าข้างเคียง (อาจเป็นหน้าแรกหรือหน้าสุดท้าย)"


def get_best_available_model(models_list):
    current_time = time.time()
    st.session_state.exhausted_models = {k: v for k, v in st.session_state.exhausted_models.items() if v > current_time}
    preferred = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.1-flash-lite"]
    if not models_list:
        return "gemini-2.5-flash"
    sorted_models = sorted(models_list, key=lambda x: next((i for i, p in enumerate(preferred) if p in x), 99))
    for m in sorted_models:
        if m not in st.session_state.exhausted_models:
            return m
    return sorted_models[0]


def calc_optimal_fontsize_book(html_text, rect_width, rect_height):
    """
    คำนวณขนาดฟอนต์ภาษาไทยสำหรับเนื้อหาหนังสือเต็มหน้า (Prose Translation)
    ให้ขนาดพอดีกับกรอบฝั่งขวา อ่านสบายตาและไม่ตกขอบล่าง
    """
    if not html_text or rect_width <= 0 or rect_height <= 0:
        return 14

    block_split = re.sub(r'</?(li|p|div|tr|h\d|br|blockquote)[^>]*>', '\n', html_text)
    raw_lines = [re.sub(r'<[^>]+>', '', ln).strip() for ln in block_split.split('\n')]
    raw_lines = [ln for ln in raw_lines if ln]

    if not raw_lines:
        return 14

    thai_combining = r'[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]'
    eff_lengths = [max(1, len(re.sub(thai_combining, '', ln))) for ln in raw_lines]
    num_blocks = len(eff_lengths)

    max_f = 22
    min_f = 10
    char_width_factor = 0.43  # เผื่อพื้นที่สำหรับภาษาไทยผสมศัพท์อังกฤษ
    line_height_factor = 1.44
    target_fill_ratio = 0.90

    for f_size in range(max_f, min_f - 1, -1):
        usable_w = max(60.0, rect_width - 24.0)
        chars_per_line = max(12.0, usable_w / (f_size * char_width_factor))

        total_lines = 0.0
        for length in eff_lengths:
            total_lines += math.ceil(length / chars_per_line)

        block_spacing_lines = num_blocks * 0.42
        est_height = (total_lines + block_spacing_lines) * (f_size * line_height_factor)

        if est_height <= rect_height * target_fill_ratio:
            return f_size

    return min_f


def format_translation_html(text, bold_color="#0F172A"):
    """แปลง Markdown คำแปลเป็น HTML ที่สะอาด อ่านง่ายเหมือนหน้าหนังสือแปลจริง"""
    if not text:
        return ""

    # จัดสีตัวหนาให้เด่นอ่านง่ายตามที่ผู้ใช้เลือก
    styled_text = re.sub(
        r'\*\*(.*?)\*\*',
        f"<strong style='color: {bold_color}; font-weight: 700;'>\\1</strong>",
        text
    )

    html = markdown.markdown(styled_text, extensions=['tables', 'nl2br'])

    # แปลงป้ายกำกับภาพประกอบ / หมายเหตุผู้แปล (ถ้ามี) ให้เป็นกล่องสะอาดตา
    replacements = [
        ("คำอธิบายภาพ/กราฟ:", "<div class='box-figure'><b style='color: #1D4ED8;'>📊 คำอธิบายภาพ/กราฟ:</b></div>"),
        ("<strong>คำอธิบายภาพ/กราฟ:</strong>", "<div class='box-figure'><b style='color: #1D4ED8;'>📊 คำอธิบายภาพ/กราฟ:</b></div>"),
        ("หมายเหตุผู้แปล:", "<div class='box-note'><b style='color: #B45309;'>📌 หมายเหตุเสริมบริบท:</b></div>"),
        ("<strong>หมายเหตุผู้แปล:</strong>", "<div class='box-note'><b style='color: #B45309;'>📌 หมายเหตุเสริมบริบท:</b></div>"),
    ]
    for old, new in replacements:
        html = html.replace(old, new)
        html = html.replace(f"<p>{new}</p>", new)

    return html


def get_book_layout_preview(margin_right_pct):
    right_flex = max(0.35, min(1.3, margin_right_pct / 100.0))
    html_str = f"""
    <div style="width: 100%; height: 155px; border-radius: 10px; background: white; border: 2px solid #CBD5E1; display: flex; flex-direction: row; overflow: hidden; margin-top: 8px;">
        <div style="flex: 1; background: #F1F5F9; border-right: 2px dashed #94A3B8; padding: 10px; display: flex; flex-direction: column; align-items: center; justify-content: center; font-size: 11px; color: #475569; font-weight: 700;">
            <span>📄 ต้นฉบับภาษาอังกฤษ</span>
            <span style="font-size: 9px; font-weight: 400; margin-top: 4px;">(100%)</span>
        </div>
        <div style="flex: {right_flex}; background: #FFFFFF; padding: 10px; display: flex; flex-direction: column; align-items: center; justify-content: center; font-size: 11px; color: #1E40AF; font-weight: 700;">
            <span>🇹🇭 คำแปลภาษาไทย</span>
            <span style="font-size: 9px; font-weight: 400; color: #64748B; margin-top: 4px;">(กว้าง {margin_right_pct}%)</span>
        </div>
    </div>
    """
    st.markdown(html_str, unsafe_allow_html=True)


def translate_single_page(target_idx, active_m, temperature, max_tokens, use_hybrid_vision, bold_keywords, add_brief_note, skip_deeper):
    """ฟังก์ชันแกนหลักสำหรับแปล 1 หน้า (ใช้ได้ทั้งแบบรันอัตโนมัติและกดแปลซ่อมทีละหน้า)"""
    doc_d = fitz.open(stream=st.session_state.pdf_bytes, filetype="pdf")
    try:
        raw_text = extract_clean_page_text(doc_d, target_idx)
        bridge_context = build_cross_page_bridge(doc_d, target_idx)

        # ส่งภาพประกอบไปด้วยเมื่อเปิดโหมด Hybrid หรือเมื่อหน้านั้นเป็นสแกนภาพ (ข้อความดิบน้อยมาก)
        need_image = use_hybrid_vision or (len(raw_text) < 80)
        img = None
        if need_image:
            p_img = doc_d[target_idx].get_pixmap(dpi=110)
            img = Image.open(io.BytesIO(p_img.tobytes("png")))
    finally:
        doc_d.close()

    # สร้างเงื่อนไขเสริมตามสวิตช์ที่ผู้ใช้เลือก
    extra_rules = []
    if bold_keywords:
        extra_rules.append("- **เน้นตัวหนา (`**คำสำคัญ**`)** ที่คำศัพท์หลัก แนวคิดสำคัญ หรือข้อสรุปสำคัญของแต่ละย่อหน้า เพื่อช่วยให้ผู้อ่านกวาดสายตาจับใจความได้เร็วโดยไม่หลุดโฟกัส")
    else:
        extra_rules.append("- ใช้ตัวหนาเฉพาะจุดที่ต้นฉบับทำตัวหนาหรือหัวข้อเท่านั้น")

    if add_brief_note:
        extra_rules.append("- หากในหน้านี้มีสำนวนเฉพาะทางหรือแนวคิดที่ซับซ้อน สามารถเพิ่มหัวข้อสั้นๆ ท้ายหน้าว่า `หมายเหตุผู้แปล:` (ไม่เกิน 2 บรรทัด) เพื่อช่วยขยายความให้เข้าใจง่ายขึ้น แต่ห้ามแทรกปนเข้าไปในเนื้อหาคำแปลหลัก")
    else:
        extra_rules.append("- **ห้ามเพิ่มความเห็นส่วนตัวหรือบทสรุปเอง** แปลเฉพาะสิ่งที่ผู้เขียนเขียนไว้ในหน้านี้เท่านั้น")

    if skip_deeper:
        extra_rules.append("- หากในหน้านี้มีหัวข้อ `Deeper Discussion of This Chart` ให้ **ข้ามการแปลหัวข้อนี้ไป** โดยระบุเพียง 1 บรรทัดว่า `*(ข้ามส่วน Deeper Discussion ตามการตั้งค่า)*`")

    extra_rules_str = "\n".join(extra_rules)

    prompt = (
        st.session_state.custom_prompt_text
        .replace("{glossary}", st.session_state.glossary_text or DEFAULT_GLOSSARY)
        .replace("{bridge_context}", bridge_context)
        .replace("{raw_text}", raw_text if raw_text else "(หน้านี้ไม่มีชั้นข้อความดิบ กรุณาอ่านจากภาพโดยตรง)")
        .replace("{extra_rules}", extra_rules_str)
        .replace("{current_page}", str(target_idx + 1))
    )

    model = genai.GenerativeModel(active_m)
    config = GenerationConfig(
        max_output_tokens=max_tokens,
        temperature=temperature
    )
    safety = {
        HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
        HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE
    }

    payload = [prompt, img] if img is not None else [prompt]

    retry_count = 0
    while retry_count < 2:
        try:
            resp = model.generate_content(payload, safety_settings=safety, generation_config=config)
            final_text = resp.text.strip()
            st.session_state.estimated_tokens_used += (len(prompt) // 3) + len(final_text)

            if "NON_CONTENT" in final_text and len(final_text) < 40:
                final_text = ""

            st.session_state.processed_data[target_idx] = {"ai_text": final_text, "user_text": ""}
            save_workspace()
            return True, active_m, ""

        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "Quota" in error_msg:
                st.session_state.exhausted_models[active_m] = time.time() + 60
                time.sleep(1.5)
                new_model = get_best_available_model(st.session_state.flash_models_list)
                if new_model and new_model != active_m:
                    active_m = new_model
                    st.session_state.current_active_model = new_model
                    model = genai.GenerativeModel(new_model)
                    retry_count += 1
                else:
                    st.session_state.processed_data[target_idx] = {
                        "ai_text": "⚠️ โควต้าเต็มทุกโมเดล กด Pause รอ 1 นาทีแล้วกด Continue ครับ",
                        "user_text": ""
                    }
                    return False, active_m, error_msg
            else:
                st.session_state.processed_data[target_idx] = {"ai_text": f"⚠️ Error: {error_msg}", "user_text": ""}
                return False, active_m, error_msg

    return False, active_m, "Retry exceeded"


# --- 4. Sidebar: การตั้งค่านักแปลหนังสือ ---
with st.sidebar:
    st.markdown("<h2 style='color: #1E293B;'>📖 BookTranslate Settings</h2>", unsafe_allow_html=True)
    is_locked = st.session_state.is_running

    api_input = st.text_input("🔑 ใส่ Gemini API Key:", type="password", value=st.session_state.user_api_key, disabled=is_locked)
    if api_input != st.session_state.user_api_key:
        st.session_state.user_api_key = api_input
        save_workspace()
        st.rerun()

    api_key = st.session_state.user_api_key

    if api_key:
        try:
            genai.configure(api_key=api_key)
            if not st.session_state.flash_models_list:
                all_models = [m.name.replace("models/", "") for m in genai.list_models() if 'generateContent' in m.supported_generation_methods]
                flash_models = [m for m in all_models if "flash" in m.lower()]
                if not flash_models:
                    flash_models = ["gemini-2.5-flash"]
                # แนะนำ gemini-2.5-flash เป็นอันดับแรกสำหรับงานแปลภาษาไทยที่สละสลวยและแม่นบริบท
                flash_models = sorted(
                    flash_models,
                    key=lambda x: 0 if x == "gemini-2.5-flash" else (1 if "2.5-flash-lite" in x else (2 if "3.1-flash-lite" in x else 3))
                )
                st.session_state.flash_models_list = flash_models

            if is_locked:
                st.info("🔒 ล็อกการตั้งค่าขณะกำลังแปล")
            else:
                display_options = []
                model_map = {}
                for m in st.session_state.flash_models_list:
                    status = "⏳ [รอ]" if m in st.session_state.exhausted_models else "✅ [พร้อม]"
                    opt = f"{status} {m}"
                    display_options.append(opt)
                    model_map[opt] = m
                selected_display = st.selectbox("AI Model (สลับอัตโนมัติเมื่อเต็มโควต้า):", display_options, index=0)
                st.session_state.current_active_model = model_map[selected_display]
        except Exception:
            st.error("API Key ไม่ถูกต้อง หรือไม่สามารถดึงรายชื่อโมเดลได้")

    st.markdown("### 💳 Token Tracker")
    token_used = st.session_state.estimated_tokens_used
    st.progress(min(token_used / 1000000, 1.0))
    st.caption(f"ใช้ไปแล้วประมาณ: **{token_used:,} Tokens**")

    st.divider()
    st.markdown("### 📐 พื้นที่ฝั่งขวาของกระดาษ (PDF Layout)")
    margin_right_pct = st.slider(
        "ความกว้างพื้นที่คำแปลฝั่งขวา (% เทียบกับต้นฉบับ)",
        min_value=50, max_value=130, value=100, step=5,
        help="100% = กว้างเท่าหน้าหนังสือต้นฉบับ (1:1) เหมาะสำหรับแปลครบทุกย่อหน้าและอ่านสบายตา",
        disabled=is_locked
    )
    get_book_layout_preview(margin_right_pct)

    bold_style = st.selectbox(
        "สีตัวหนาสำหรับคำสำคัญ:",
        ["น้ำเงินเข้ม/ดำธรรมชาติ (#0F172A - อ่านเหมือนหนังสือ)", "แดงเน้นจุดโฟกัส (#B91C1C)", "น้ำเงินสดเน้นศัพท์ (#1D4ED8)"],
        index=0,
        disabled=is_locked
    )
    bold_hex = "#0F172A" if "#0F172A" in bold_style else ("#B91C1C" if "#B91C1C" in bold_style else "#1D4ED8")

    st.divider()
    st.markdown("### 🎯 ความแม่นยำและสไตล์การแปล")
    use_hybrid_vision = st.checkbox(
        "👁️ โหมด Hybrid (ส่งข้อความดิบ + ภาพหน้าหนังสือ)",
        value=True,
        help="แนะนำให้เปิด! ข้อความดิบช่วยกันแปลตกหล่น และภาพช่วยให้อ่านกราฟ/คำอธิบายรูปได้ตรงบริบท",
        disabled=is_locked
    )
    bold_keywords = st.checkbox("✨ เน้นตัวหนาที่คำสำคัญให้อ่านง่าย", value=True, disabled=is_locked)
    add_brief_note = st.checkbox("📌 อนุญาตให้แทรกหมายเหตุเสริมสั้นๆ ท้ายหน้า (เฉพาะศัพท์ยาก)", value=False, disabled=is_locked)
    st.session_state.skip_deeper_discussion = st.checkbox(
        "⏩ ข้ามส่วน 'Deeper Discussion of This Chart' (เหมาะสำหรับอ่าน Al Brooks รอบแรก)",
        value=st.session_state.skip_deeper_discussion,
        disabled=is_locked
    )

    c_p1, c_p2 = st.columns(2)
    with c_p1:
        temperature = st.slider("Temperature", 0.0, 0.7, 0.2, 0.05, help="0.1–0.2 แปลตรงต้นฉบับที่สุด ไม่แต่งเติม", disabled=is_locked)
    with c_p2:
        max_tokens = st.number_input("Max Tokens", min_value=1000, max_value=8192, value=6000, step=500, disabled=is_locked)

    st.divider()
    st.markdown("### 📚 คลังคำศัพท์เฉพาะทาง (Glossary Lock)")
    st.session_state.glossary_text = st.text_area(
        "กำหนดคำศัพท์ที่ต้องคงรูปอังกฤษหรือแปลให้เหมือนกันทั้งเล่ม:",
        value=st.session_state.glossary_text if st.session_state.glossary_text else DEFAULT_GLOSSARY,
        height=180,
        disabled=is_locked
    )

    st.markdown("### 🛠️ ปรับแต่ง Prompt นักแปลมืออาชีพ")
    use_custom_prompt = st.checkbox("เปิดแก้ไข Prompt แปลหลัก", value=st.session_state.use_custom_prompt, disabled=is_locked)

    base_translation_prompt = """คุณคือนักแปลหนังสือการลงทุนและเทคนิคอลระดับมืออาชีพที่เชี่ยวชาญภาษาอังกฤษและภาษาไทยอย่างลึกซึ้ง
ภารกิจของคุณ: แปลเนื้อหา **เฉพาะหน้า {current_page}** จากภาษาอังกฤษเป็นภาษาไทย โดยรักษา **ความหมาย เจตนา น้ำเสียง และลำดับตรรกะของผู้เขียนต้นฉบับให้ตรงเป๊ะ 100%** แต่อ่านลื่นไหลเป็นธรรมชาติเหมือนหนังสือแปลคุณภาพสูง

**คลังคำศัพท์และกฎการใช้คำ (ต้องยึดตามนี้ตลอดทั้งเล่ม):**
{glossary}

**บริบทหน้าข้างเคียง (ใช้อ้างอิงความต่อเนื่องของประโยคและโทนภาษาเท่านั้น ห้ามนำมาแปลซ้ำ):**
{bridge_context}

**ข้อความดิบจากหน้าปัจจุบัน (หน้า {current_page}):**
\"\"\"
{raw_text}
\"\"\"

**กฎเหล็กในการแปล (ต้องปฏิบัติตามอย่างเคร่งครัด):**
1. **แปลครบทุกย่อหน้า ทุกประโยค และทุกหัวข้อ** ห้ามสรุปย่อ ห้ามตัดทอน ห้ามข้ามรายละเอียด และห้ามเติมข้อมูลที่ผู้เขียนไม่ได้เขียน
2. **ห้ามทักทาย ห้ามเกริ่นนำ** (เช่น ห้ามเขียน "นี่คือคำแปลหน้า..." หรือ "ต่อไปนี้คือ...") ให้เริ่มแปลเนื้อหาทันที
3. **รักษารูปแบบโครงสร้างตามต้นฉบับ:**
   - หัวข้อใหญ่/หัวข้อย่อย ให้ใส่ `#` หรือ `##` หรือ `###` ตามลำดับ
   - แยกย่อหน้าให้ตรงกับต้นฉบับทุกประการ (1 ย่อหน้าอังกฤษ = 1 ย่อหน้าไทย) เพื่อให้อ่านเทียบซ้าย-ขวาได้ทันที
   - หากมีรายการ Bullet Point หรือหมายเลข ให้คงรูปแบบเดิมไว้
   - หากในหน้านี้มี **คำบรรยายใต้ภาพ/กราฟ (Figure / Chart Caption)** หรือข้อความที่ชี้บนกราฟ ให้แปลไว้ในรูปแบบ Blockquote (`> `) หรือขึ้นต้นด้วย `คำอธิบายภาพ/กราฟ:` เพื่อให้แยกจากเนื้อหาหลักชัดเจน
4. **กรณีประโยคตัดค้างระหว่างหน้า:**
   - ถ้าบรรทัดแรกของหน้านี้เป็นส่วนต่อจากประโยคที่ค้างมาจากหน้าก่อน ให้ดูบริบทจากหน้าก่อนหน้าแล้วแปลต่อให้เชื่อมความหมายได้ถูกต้อง (อาจขึ้นต้นด้วย `...` เพื่อให้รู้ว่าต่อจากหน้าก่อน)
   - ถ้าบรรทัดสุดท้ายของหน้านี้ยังไม่จบประโยค ให้ดูต้นหน้าถัดไปเพื่อให้แปลไวยากรณ์ได้ถูกต้อง แต่ให้หยุดแปลแค่ส่วนที่ปรากฏอยู่ในหน้าปัจจุบันเท่านั้น (ลงท้ายด้วย `...`)
5. **ภาษาไทยต้องชัดเจน อ่านง่าย ไม่ติดสำนวนแปลตรงตัว (Translationese):** แปลงโครงสร้างประโยคอังกฤษที่ซับซ้อนให้เป็นประโยคไทยที่เข้าใจง่ายทันที โดยไม่ทำให้เหตุและผลของต้นฉบับเพี้ยนไปแม้แต่นิดเดียว
6. หากหน้านี้เป็นหน้าว่าง หน้าปกที่ไม่มีเนื้อหา หรือหน้าเลขหน้าเปล่าๆ ให้ตอบแค่คำว่า `NON_CONTENT`

**คำสั่งเพิ่มเติม:**
{extra_rules}"""

    if use_custom_prompt:
        st.session_state.custom_prompt_text = st.text_area(
            "แก้ไข Prompt (ห้ามลบตัวแปรในวงเล็บปีกกา {})",
            value=st.session_state.custom_prompt_text if st.session_state.custom_prompt_text else base_translation_prompt,
            height=260,
            disabled=is_locked
        )
    else:
        st.session_state.custom_prompt_text = base_translation_prompt
    st.session_state.use_custom_prompt = use_custom_prompt

    if st.button("💾 บันทึกการตั้งค่า & Glossary", use_container_width=True):
        save_workspace()
        st.toast("บันทึกการตั้งค่าเรียบร้อยแล้ว!")

    current_settings = {
        "m_right": margin_right_pct, "hybrid": use_hybrid_vision,
        "bold": bold_keywords, "note": add_brief_note,
        "skip_dd": st.session_state.skip_deeper_discussion,
        "temp": temperature, "max_tok": max_tokens
    }
    if not is_locked and st.session_state.last_settings and current_settings != st.session_state.last_settings:
        st.session_state.settings_changed_alert = True
    st.session_state.last_settings = current_settings


# --- 5. หน้าหลัก: อัปโหลดและจัดการไฟล์หนังสือ ---
st.markdown("<div class='main-header'>📖 BookTranslate Pro: แปลหนังสือเทียบหน้าต่อหน้า (Side-by-Side)</div>", unsafe_allow_html=True)
st.markdown("<div class='sub-badge'>✨ แปลครบทุกย่อหน้า ตรงบริบทผู้เขียน 100% | เชื่อมประโยคข้ามหน้าอัตโนมัติ | ส่งออก PDF ขยายพื้นที่ฝั่งขวา</div>", unsafe_allow_html=True)

if not st.session_state.pdf_bytes:
    if os.path.exists(WORKSPACE_META_FILE) and os.path.exists(WORKSPACE_PDF_FILE):
        st.info("💾 **พบหนังสือที่แปลค้างไว้!** (ระบบ Auto-save รองรับหนังสือหนา 400–600+ หน้า)")
        if st.button("🔄 กู้คืนงานแปลที่ทำค้างไว้", type="primary"):
            with st.spinner("กำลังโหลดข้อมูล..."):
                if load_workspace():
                    st.success("กู้คืนสำเร็จ!")
                    time.sleep(0.4)
                    st.rerun()
                else:
                    st.error("ไฟล์กู้คืนมีปัญหา")

    uploaded_file = st.file_uploader("อัปโหลดหนังสือต้นฉบับภาษาอังกฤษ (PDF) - เช่น Al Brooks, Wyckoff 2.0", type="pdf")
    if uploaded_file:
        with st.status(f"กำลังนำเข้าหนังสือ: {uploaded_file.name}...", expanded=True) as status:
            st.session_state.pdf_bytes = uploaded_file.getvalue()
            st.session_state.pdf_name = uploaded_file.name
            doc_tmp = fitz.open(stream=st.session_state.pdf_bytes, filetype="pdf")
            total_p = len(doc_tmp)
            doc_tmp.close()
            st.session_state.selected_pages = list(range(total_p))
            save_workspace(save_pdf_binary=True)
            status.update(label=f"✅ นำเข้าสำเร็จ: {uploaded_file.name} ({total_p} หน้า)", state="complete")
        st.rerun()
else:
    doc_meta = fitz.open(stream=st.session_state.pdf_bytes, filetype="pdf")
    total_pages = len(doc_meta)
    doc_meta.close()

    col_info1, col_info2 = st.columns([3, 1])
    with col_info1:
        st.info(f"📚 หนังสือปัจจุบัน: **{st.session_state.pdf_name}** (ทั้งหมด **{total_pages} หน้า** | แปลเสร็จแล้ว **{len(st.session_state.processed_data)} หน้า**)")
    with col_info2:
        if st.button("🗑️ เปลี่ยนหนังสือ (Reset)", use_container_width=True):
            st.session_state.show_reset_confirm = True

    if st.session_state.show_reset_confirm:
        st.warning("ยืนยันการล้างข้อมูลหนังสือและคำแปลทั้งหมด?")
        c1, c2 = st.columns(2)
        if c1.button("✅ ยืนยันล้างข้อมูล", type="primary"):
            clear_workspace()
            st.cache_data.clear()
            for k in list(keys_to_init.keys()):
                if k in st.session_state:
                    del st.session_state[k]
            st.rerun()
        if c2.button("❌ ยกเลิก"):
            st.session_state.show_reset_confirm = False
            st.rerun()


# --- 6. ระบบเลือกช่วงหน้าที่ต้องการแปล (เช่น แปลเฉพาะบทที่สำคัญก่อน) ---
if st.session_state.pdf_bytes and not is_locked:
    if "expander_open" not in st.session_state:
        st.session_state.expander_open = False

    if st.session_state.expander_open:
        with st.expander(f"📑 เลือกหน้าที่ต้องการแปล (เลือกไว้ {len(st.session_state.selected_pages)}/{total_pages} หน้า)", expanded=True):
            c_btn1, c_btn2, c_btn3, c_btn4 = st.columns([1, 1, 2.2, 1.5])
            if c_btn1.button("✅ เลือกทั้งหมด", use_container_width=True):
                st.session_state.selected_pages = list(range(total_pages))
                st.rerun()
            if c_btn2.button("❌ ล้างที่เลือก", use_container_width=True):
                st.session_state.selected_pages = []
                st.rerun()
            with c_btn3:
                range_input = st.text_input(
                    "ระบุช่วงหน้า PDF (เช่น 25-45, 70-115, 290-360):",
                    label_visibility="collapsed",
                    placeholder="ระบุช่วงหน้า PDF เช่น 15-40, 60-95"
                )
            if c_btn4.button("🎯 เลือกตามช่วงหน้า", use_container_width=True) and range_input:
                new_sel = set()
                for part in range_input.split(","):
                    part = part.strip()
                    if "-" in part:
                        try:
                            s, e = map(int, part.split("-"))
                            new_sel.update(range(max(0, s - 1), min(total_pages, e)))
                        except Exception:
                            pass
                    elif part.isdigit():
                        idx_p = int(part) - 1
                        if 0 <= idx_p < total_pages:
                            new_sel.add(idx_p)
                if new_sel:
                    st.session_state.selected_pages = sorted(list(new_sel))
                    st.rerun()

            ITEMS_PER_PAGE = 20
            max_cust_pages = max(1, math.ceil(total_pages / ITEMS_PER_PAGE))
            c_p1, c_p2, c_p3 = st.columns([1, 2, 1])
            with c_p2:
                cust_page = st.number_input(f"ดูตัวอย่างหน้าชุดที่ (1 - {max_cust_pages}):", min_value=1, max_value=max_cust_pages, value=st.session_state.customizer_page + 1) - 1
                st.session_state.customizer_page = cust_page

            start_idx = cust_page * ITEMS_PER_PAGE
            end_idx = min(total_pages, start_idx + ITEMS_PER_PAGE)

            doc_thumb = fitz.open(stream=st.session_state.pdf_bytes, filetype="pdf")
            cols_per_row = 5
            for row_idx in range(start_idx, end_idx, cols_per_row):
                cols = st.columns(cols_per_row)
                for col_idx in range(cols_per_row):
                    page_num = row_idx + col_idx
                    if page_num < end_idx:
                        with cols[col_idx]:
                            pix = doc_thumb[page_num].get_pixmap(dpi=36)
                            st.image(pix.tobytes("png"), use_container_width=True)
                            is_checked = st.checkbox(f"หน้า {page_num+1}", value=(page_num in st.session_state.selected_pages), key=f"sel_chk_{page_num}")
                            if is_checked and page_num not in st.session_state.selected_pages:
                                st.session_state.selected_pages.append(page_num)
                            elif not is_checked and page_num in st.session_state.selected_pages:
                                st.session_state.selected_pages.remove(page_num)
            doc_thumb.close()

            if st.button("💾 ยืนยันหน้าที่เลือกและพับเก็บ", type="primary", use_container_width=True):
                st.session_state.expander_open = False
                save_workspace()
                st.rerun()
    else:
        if st.button(f"⚙️ เลือกหน้า / ระบุช่วงบทที่ต้องการแปล (ปัจจุบันเลือกไว้ {len(st.session_state.selected_pages)}/{total_pages} หน้า)"):
            st.session_state.expander_open = True
            st.rerun()


# --- 7. ปุ่มควบคุมการแปล ---
if st.session_state.pdf_bytes:
    if st.session_state.settings_changed_alert and not st.session_state.is_running:
        st.warning("🔔 ตรวจพบการเปลี่ยนการตั้งค่า: หน้าถัดไปที่จะแปลจะใช้การตั้งค่าใหม่ทันที")
        if st.button("รับทราบ"):
            st.session_state.settings_changed_alert = False
            st.rerun()

    if st.session_state.show_start_popup:
        with st.container():
            st.markdown("### 📊 ตรวจสอบก่อนเริ่มแปลหนังสือ")
            pages_to_do = len([i for i in st.session_state.selected_pages if i not in st.session_state.processed_data])
            est_tokens = pages_to_do * 2200
            st.info(f"""
            - จำนวนหน้าที่ยังไม่ได้แปล: **{pages_to_do} หน้า**
            - โหมดข้อมูล: **{'Hybrid (ข้อความดิบ + ภาพ 110 DPI)' if use_hybrid_vision else 'ข้อความดิบอย่างเดียว'}**
            - เชื่อมประโยคข้ามหน้า: **เปิดใช้งานอัตโนมัติ (หน้าก่อนหน้า + หน้าถัดไป)**
            - คาดการณ์ Token ที่ใช้: **~{est_tokens:,} Tokens**
            """)
            c_start1, c_start2 = st.columns(2)
            if c_start1.button("✅ ยืนยันเริ่มแปล", type="primary"):
                if not api_key:
                    st.error("กรุณาใส่ Gemini API Key ในแถบด้านซ้ายก่อนครับ")
                else:
                    if not st.session_state.current_active_model or st.session_state.current_active_model in st.session_state.exhausted_models:
                        st.session_state.current_active_model = get_best_available_model(st.session_state.flash_models_list)
                    st.session_state.is_running = True
                    st.session_state.stop_clicked = False
                    st.session_state.show_start_popup = False
                    st.rerun()
            if c_start2.button("❌ ยกเลิก"):
                st.session_state.show_start_popup = False
                st.rerun()

    action_placeholder = st.empty()

    col_run1, col_ctrl2 = st.columns([1.2, 1])
    if col_run1.button("🚀 Start / Continue แปลต่อ", type="primary", disabled=is_locked, use_container_width=True):
        st.session_state.show_start_popup = True
        st.rerun()
    if col_ctrl2.button("🛑 Stop / Pause หยุดชั่วคราว", disabled=not st.session_state.is_running, use_container_width=True):
        st.session_state.is_running = False
        st.session_state.stop_clicked = True
        save_workspace()
        st.rerun()

    # --- 8. หน้าจออ่านหนังสือเทียบซ้าย-ขวา (Interactive Bilingual Reader) ---
    st.write("---")
    st.subheader(f"📖 อ่านเทียบต้นฉบับ & คำแปลไทย: หน้า {st.session_state.page_idx + 1} / {total_pages}")

    c_nav1, c_nav2, c_nav3 = st.columns([1, 2.5, 1])
    with c_nav1:
        if st.button("⬅️ หน้าก่อนหน้า", use_container_width=True) and st.session_state.page_idx > 0:
            st.session_state.page_idx -= 1
            st.rerun()
    with c_nav2:
        new_page = st.slider("กระโดดไปหน้า:", 1, total_pages, st.session_state.page_idx + 1, label_visibility="collapsed")
        if new_page - 1 != st.session_state.page_idx:
            st.session_state.page_idx = new_page - 1
            st.rerun()
    with c_nav3:
        if st.button("หน้าถัดไป ➡️", use_container_width=True) and st.session_state.page_idx < total_pages - 1:
            st.session_state.page_idx += 1
            st.rerun()

    curr = st.session_state.page_idx
    col_v1, col_v2 = st.columns([1, 1])

    with col_v1:
        curr_img_bytes = render_page_png(st.session_state.pdf_bytes, curr, dpi=130)
        st.image(curr_img_bytes, use_container_width=True, caption=f"ต้นฉบับภาษาอังกฤษ — หน้า {curr + 1}")

    with col_v2:
        if curr in st.session_state.processed_data:
            data = st.session_state.processed_data[curr]
            if f"editing_{curr}" not in st.session_state:
                st.session_state[f"editing_{curr}"] = False
            display_text = data.get("user_text") if data.get("user_text") else data.get("ai_text", "")

            if st.session_state[f"editing_{curr}"]:
                edited = st.text_area("แก้ไขสำนวนคำแปลหน้านี้:", value=display_text, height=480)
                ce1, ce2 = st.columns(2)
                if ce1.button("💾 บันทึกการแก้ไข", type="primary", use_container_width=True):
                    st.session_state.processed_data[curr]["user_text"] = edited
                    st.session_state[f"editing_{curr}"] = False
                    save_workspace()
                    st.rerun()
                if ce2.button("🔄 คืนค่าคำแปลต้นฉบับ AI", use_container_width=True):
                    st.session_state.processed_data[curr]["user_text"] = ""
                    st.session_state[f"editing_{curr}"] = False
                    save_workspace()
                    st.rerun()
            else:
                if not display_text.strip():
                    st.info("ℹ️ หน้านี้ไม่มีเนื้อหาให้แปล (เช่น หน้าปก/หน้าว่าง)")
                else:
                    html_content = format_translation_html(display_text, bold_color=bold_hex)
                    st.markdown(f"<div class='book-box'>{html_content}</div>", unsafe_allow_html=True)

                b_act1, b_act2 = st.columns(2)
                with b_act1:
                    if st.button("✏️ แก้ไขคำแปลหน้านี้", use_container_width=True):
                        st.session_state[f"editing_{curr}"] = True
                        if st.session_state.is_running:
                            st.session_state.is_running = False
                        st.rerun()
                with b_act2:
                    if st.button("🔄 แปลหน้านี้ใหม่ (Re-translate)", disabled=is_locked, use_container_width=True):
                        if not api_key:
                            st.error("กรุณาใส่ API Key ก่อนครับ")
                        else:
                            active_m = st.session_state.current_active_model or get_best_available_model(st.session_state.flash_models_list)
                            with st.spinner(f"กำลังแปลหน้า {curr + 1} ใหม่ด้วย {active_m}..."):
                                translate_single_page(
                                    curr, active_m, temperature, max_tokens,
                                    use_hybrid_vision, bold_keywords, add_brief_note,
                                    st.session_state.skip_deeper_discussion
                                )
                            st.rerun()
        else:
            st.info(f"⏳ หน้าที่ {curr + 1} ยังไม่ได้แปล")
            if st.button(f"⚡ แปลเฉพาะหน้า {curr + 1} ทันที", disabled=is_locked, type="primary"):
                if not api_key:
                    st.error("กรุณาใส่ API Key ก่อนครับ")
                else:
                    active_m = st.session_state.current_active_model or get_best_available_model(st.session_state.flash_models_list)
                    with st.spinner(f"กำลังแปลหน้า {curr + 1}..."):
                        translate_single_page(
                            curr, active_m, temperature, max_tokens,
                            use_hybrid_vision, bold_keywords, add_brief_note,
                            st.session_state.skip_deeper_discussion
                        )
                    st.rerun()

    # --- 9. ระบบสร้างไฟล์ PDF ขยายพื้นที่ฝั่งขวา (Side-by-Side Export) ---
    st.write("---")
    if len(st.session_state.processed_data) > 0:
        st.subheader("📦 ส่งออกไฟล์ PDF หนังสือแปลสองภาษา (ซ้ายอังกฤษ : ขวาไทย)")

        col_opt1, col_opt2 = st.columns([1.5, 1])
        with col_opt1:
            comp_level = st.selectbox(
                "🗜️ ระดับการบีบอัดไฟล์ PDF:",
                [
                    "1. บีบอัดสมดุล (แนะนำ: กราฟชัด + ไฟล์ขนาดพอดีสำหรับ iPad/GoodNotes)",
                    "2. บีบอัดขั้นสุด (ไฟล์เล็กที่สุด ประหยัดพื้นที่เครื่อง)",
                    "3. บีบอัดน้อย (รักษาความคมชัดกราฟต้นฉบับสูงสุด)"
                ],
                index=0
            )
        with col_opt2:
            export_scope = st.selectbox(
                "📄 ช่วงหน้าที่ต้องการรวมลงไฟล์ PDF:",
                [
                    "เฉพาะหน้าที่เลือกไว้ (Selected Pages)",
                    "เฉพาะหน้าที่แปลเสร็จแล้วเท่านั้น",
                    "ทุกหน้าในหนังสือต้นฉบับ"
                ],
                index=0
            )

        if st.button("📦 ประกอบไฟล์ PDF หนังสือแปลฝั่งขวา", type="primary", use_container_width=True):
            pdf_prog = st.progress(0.0, text="กำลังเตรียมสร้างไฟล์ PDF...")

            doc_in = fitz.open(stream=st.session_state.pdf_bytes, filetype="pdf")
            doc_out = fitz.open()
            arch = fitz.Archive(".")
            has_custom_font = os.path.exists("THSarabunNew.ttf")

            if export_scope == "เฉพาะหน้าที่แปลเสร็จแล้วเท่านั้น":
                pages_to_export = sorted([p for p in st.session_state.processed_data.keys() if 0 <= p < total_pages])
            elif export_scope == "เฉพาะหน้าที่เลือกไว้ (Selected Pages)":
                pages_to_export = sorted(st.session_state.selected_pages)
            else:
                pages_to_export = list(range(total_pages))

            if not pages_to_export:
                st.warning("ไม่มีหน้าที่ตรงเงื่อนไขสำหรับส่งออก")
            else:
                try:
                    font_face_css = """
                    @font-face { font-family: 'T'; src: url('THSarabunNew.ttf'); }
                    @font-face { font-family: 'T'; font-weight: bold; src: url('THSarabunNew Bold.ttf'); }
                    """ if has_custom_font else ""
                    font_family_val = "'T', sans-serif" if has_custom_font else "sans-serif"

                    total_exp = len(pages_to_export)
                    for idx_pos, i in enumerate(pages_to_export):
                        if idx_pos % 3 == 0 or idx_pos == total_exp - 1:
                            pdf_prog.progress(0.85 * ((idx_pos + 1) / total_exp), text=f"กำลังจัดหน้าหนังสือที่ {i + 1} ({idx_pos + 1}/{total_exp})...")

                        p_in = doc_in[i]
                        w, h = p_in.rect.width, p_in.rect.height

                        pad_right = w * (margin_right_pct / 100.0)
                        new_w = w + pad_right
                        new_h = h

                        p_out = doc_out.new_page(width=new_w, height=new_h)

                        # พื้นหลังสีขาวนวลสบายตาฝั่งขวา + เส้นแบ่งกลางบางๆ
                        p_out.draw_rect(fitz.Rect(0, 0, new_w, new_h), color=(1, 1, 1), fill=(1, 1, 1), width=0)
                        p_out.draw_rect(fitz.Rect(w, 0, new_w, new_h), color=(0.985, 0.99, 0.995), fill=(0.985, 0.99, 0.995), width=0)
                        p_out.draw_line(fitz.Point(w, 16), fitz.Point(w, new_h - 16), color=(0.82, 0.85, 0.89), width=0.8)

                        # วางหน้าหนังสือต้นฉบับไว้ฝั่งซ้ายเป๊ะๆ
                        p_out.show_pdf_page(fitz.Rect(0, 0, w, h), doc_in, i)

                        # วางคำแปลภาษาไทยไว้ฝั่งขวา
                        if i in st.session_state.processed_data:
                            raw_txt = st.session_state.processed_data[i].get("user_text") or st.session_state.processed_data[i].get("ai_text", "")
                            if raw_txt and "⚠️" not in raw_txt:
                                box = fitz.Rect(w + 18, 20, new_w - 18, new_h - 18)
                                html = format_translation_html(raw_txt, bold_color=bold_hex)
                                f_size = calc_optimal_fontsize_book(html, box.width, box.height)

                                header_bar = f"<div style='font-size: 0.78em; color: #64748B; border-bottom: 1px solid #E2E8F0; padding-bottom: 3px; margin-bottom: 8px;'>🇹🇭 ฉบับแปลไทย — หน้า {i + 1}</div>"

                                css = f"""
                                {font_face_css}
                                body {{ font-family: {font_family_val}; font-size: {f_size}px; line-height: 1.44; color: #1E293B; margin: 0; padding: 0; }}
                                h1, h2, h3 {{ color: #0F172A; font-weight: bold; margin: 6px 0 4px 0; font-size: 1.12em; }}
                                p {{ margin: 0 0 7px 0; }}
                                b, strong {{ font-weight: bold; }}
                                blockquote {{ background-color: #F1F5F9; border-left: 3px solid #2563EB; padding: 5px 8px; margin: 6px 0; color: #334155; }}
                                .box-figure {{ background-color: #EFF6FF; border-left: 3px solid #2563EB; padding: 4px 8px; margin: 6px 0 4px 0; }}
                                .box-note {{ background-color: #FFFBEB; border-left: 3px solid #D97706; padding: 4px 8px; margin: 6px 0 4px 0; }}
                                ul, ol {{ margin: 4px 0 7px 0; padding-left: 16px; }}
                                li {{ margin-bottom: 4px; }}
                                table {{ border-collapse: collapse; width: 100%; margin: 6px 0; }}
                                th {{ background-color: #F1F5F9; border: 1px solid #CBD5E1; padding: 4px; text-align: left; }}
                                td {{ border: 1px solid #E2E8F0; padding: 4px; }}
                                """
                                full_html = f"<style>{css}</style><body>{header_bar}{html}</body>"
                                try:
                                    # scale_low=0 ช่วยย่อฟอนต์อัตโนมัติเล็กน้อยกรณีหน้าไหนข้อความแน่นพิเศษ จะได้ไม่มีคำขาดหายตกขอบล่าง
                                    p_out.insert_htmlbox(box, full_html, archive=arch, scale_low=0)
                                except TypeError:
                                    try:
                                        p_out.insert_htmlbox(box, full_html, archive=arch)
                                    except Exception:
                                        pass
                                except Exception:
                                    try:
                                        plain_fallback = re.sub(r'<[^>]+>', '', html)
                                        p_out.insert_htmlbox(box, f"<body>{plain_fallback}</body>")
                                    except Exception:
                                        pass

                    pdf_prog.progress(0.92, text="กำลังบีบอัดและจัดเก็บไฟล์ PDF...")
                    try:
                        doc_out.subset_fonts()
                    except Exception:
                        pass

                    if "2. บีบอัดขั้นสุด" in comp_level:
                        try:
                            doc_out.rewrite_images(dpi_threshold=130, dpi_target=95, quality=68)
                        except Exception:
                            pass
                        final_bytes = doc_out.tobytes(garbage=4, deflate=True, clean=True)
                    elif "1. บีบอัดสมดุล" in comp_level:
                        try:
                            doc_out.rewrite_images(dpi_threshold=180, dpi_target=135, quality=82)
                        except Exception:
                            pass
                        final_bytes = doc_out.tobytes(garbage=4, deflate=True, clean=True)
                    else:
                        final_bytes = doc_out.tobytes(garbage=3, deflate=True)

                    st.session_state.compiled_pdf_bytes = final_bytes
                    st.session_state.compiled_pdf_size_mb = len(final_bytes) / (1024 * 1024)
                    pdf_prog.empty()
                finally:
                    doc_out.close()
                    doc_in.close()
                    gc.collect()

        if st.session_state.compiled_pdf_bytes:
            st.success(f"🎉 สร้างไฟล์หนังสือแปลสองภาษาสำเร็จ! ขนาดไฟล์: **{st.session_state.compiled_pdf_size_mb:.2f} MB**")
            st.download_button(
                label=f"💾 ดาวน์โหลดไฟล์ PDF หนังสือแปลฝั่งขวา ({st.session_state.compiled_pdf_size_mb:.2f} MB)",
                data=st.session_state.compiled_pdf_bytes,
                file_name=f"TH_SideBySide_{st.session_state.pdf_name}",
                mime="application/pdf",
                type="primary",
                use_container_width=True
            )

    # --- 10. ระบบแปลอัตโนมัติทีละหน้า (Sequential Book Translator) ---
    if st.session_state.is_running and not st.session_state.stop_clicked:
        active_m = st.session_state.current_active_model or get_best_available_model(st.session_state.flash_models_list)

        target = None
        is_recheck = False

        # ซ่อมหน้าที่ Error ก่อน
        for i in st.session_state.selected_pages:
            if i in st.session_state.processed_data and "⚠️" in st.session_state.processed_data[i].get("ai_text", ""):
                target = i
                is_recheck = True
                break

        # หาหน้าถัดไปที่ยังไม่ได้แปล
        if target is None:
            target = next((i for i in st.session_state.selected_pages if i not in st.session_state.processed_data), None)

        if target is not None:
            if is_recheck:
                st.session_state.status_mode = 'yellow'
                icon, msg = "🔄", f"กำลังซ่อมคำแปลหน้าที่ Error (หน้า {target + 1})"
            else:
                st.session_state.status_mode = 'blue'
                done_count = len([k for k in st.session_state.selected_pages if k in st.session_state.processed_data])
                icon, msg = "📖", f"กำลังแปลหน้าที่ {target + 1} (เสร็จแล้ว {done_count}/{len(st.session_state.selected_pages)} หน้า)"

            action_placeholder.markdown(
                f"<div class='status-{st.session_state.status_mode}'><b>{icon} {msg}</b><br>"
                f"🤖 โมเดล: <code>{active_m}</code> | Temperature: <code>{temperature}</code> | โหมดเชื่อมประโยคข้ามหน้า</div>",
                unsafe_allow_html=True
            )

            ok, new_active_m, err = translate_single_page(
                target, active_m, temperature, max_tokens,
                use_hybrid_vision, bold_keywords, add_brief_note,
                st.session_state.skip_deeper_discussion
            )
            st.session_state.current_active_model = new_active_m

            # เลื่อนหน้าแสดงผลตามหน้าที่เพิ่งแปลเสร็จเพื่อให้ดูความคืบหน้าได้สดๆ
            st.session_state.page_idx = target

            if not ok and ("โควต้าเต็มทุกโมเดล" in st.session_state.processed_data.get(target, {}).get("ai_text", "")):
                st.session_state.is_running = False
                st.session_state.stop_clicked = True

            time.sleep(0.08)
            st.rerun()
        else:
            st.session_state.is_running = False
            save_workspace()
            action_placeholder.markdown(
                "<div class='status-blue' style='border-left-color: #38A169; color: #2F855A; background: #F0FFF4;'>"
                "<b>✅ แปลครบทุกหน้าที่เลือกแล้ว!</b><br>"
                "คุณสามารถกดปุ่ม <b>📦 ประกอบไฟล์ PDF หนังสือแปลฝั่งขวา</b> ด้านล่างได้เลยครับ</div>",
                unsafe_allow_html=True
            )
