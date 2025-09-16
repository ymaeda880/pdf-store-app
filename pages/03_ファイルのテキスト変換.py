# pages/03_Any_Files_to_Text.py
import io
import os
from datetime import datetime, timedelta
from pathlib import Path
import unicodedata
import streamlit as st

# --- PDF関連
import pdfplumber
from pdf2image import convert_from_path
import pytesseract
from PIL import Image, ImageOps

# --- Office/表計算/スライド
import pandas as pd
from docx import Document
try:
    from pptx import Presentation
    HAS_PPTX = True
except Exception:
    HAS_PPTX = False

# 任意: HEIC対応
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HAS_HEIF = True
except Exception:
    HAS_HEIF = False

st.set_page_config(page_title="フォルダ一括テキスト化（PDF/画像/Officeほか）", page_icon="🧰", layout="wide")

# -------------------------
# 共通ユーティリティ
# -------------------------
def _normalize_text(s: str) -> str:
    if not isinstance(s, str):
        s = str(s)
    s = s.replace("\x0c", "")
    return unicodedata.normalize("NFKC", s)

def _preprocess_for_ocr(img: Image.Image) -> Image.Image:
    g = img.convert("L")
    g = ImageOps.autocontrast(g)
    return g

def _read_text_file(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return p.read_text(encoding="cp932", errors="ignore")

# -------------------------
# 抽出器（ファイル種別別）
# -------------------------
def extract_from_pdf(p: Path, *, lang: str, min_chars: int, dpi: int, ocr_config: str, log) -> str:
    data = p.read_bytes()
    parts = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        log(f"  - PDFページ数: {len(pdf.pages)}")
        for i, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").strip()
            use_ocr = len(text) < min_chars
            if not use_ocr:
                lines = [ln for ln in text.splitlines() if ln.strip()]
                if len(lines) <= 2 and len(text) < (min_chars * 1.5):
                    use_ocr = True
            if use_ocr:
                try:
                    images = convert_from_path(io.BytesIO(data), dpi=dpi, first_page=i, last_page=i)
                except TypeError:
                    import tempfile
                    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=True) as tmp:
                        tmp.write(data); tmp.flush()
                        images = convert_from_path(tmp.name, dpi=dpi, first_page=i, last_page=i)
                img = images[0]
                rot = (page.rotation or 0) % 360
                if rot:
                    img = img.rotate(-rot, expand=True)
                img = _preprocess_for_ocr(img)
                text = pytesseract.image_to_string(img, lang=lang, config=ocr_config)
                log(f"    - Page {i}: OCR 🔍")
            else:
                log(f"    - Page {i}: pdfplumber ✅")
            parts.append(_normalize_text(text))
    return "\n".join(parts)

def extract_from_image(p: Path, *, lang: str, ocr_config: str, log) -> str:
    img = Image.open(p)
    img = _preprocess_for_ocr(img)
    text = pytesseract.image_to_string(img, lang=lang, config=ocr_config)
    log("  - 画像OCR 🔍")
    return _normalize_text(text)

def extract_from_docx(p: Path, log) -> str:
    doc = Document(str(p))
    texts = []
    for para in doc.paragraphs:
        texts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            texts.append("\t".join(cell.text for cell in row.cells))
    log("  - Word(docx) 読み取り ✅")
    return _normalize_text("\n".join(texts))

def extract_from_pptx(p: Path, log) -> str:
    prs = Presentation(str(p))
    texts = []
    for si, slide in enumerate(prs.slides, start=1):
        slide_texts = []
        for shape in slide.shapes:
            if hasattr(shape, "text"):
                slide_texts.append(shape.text)
        texts.append(f"[Slide {si}]\n" + "\n".join(slide_texts))
    log("  - PowerPoint(pptx) 読み取り ✅")
    return _normalize_text("\n\n".join(texts))

def extract_from_excel(p: Path, log) -> str:
    xl = pd.ExcelFile(p)  # xlsx（openpyxl）
    sheets_text = []
    for name in xl.sheet_names:
        df = xl.parse(name)
        sheets_text.append(f"[Sheet: {name}]\n" + df.to_csv(index=False))
    log(f"  - Excel 読み取り ✅（{len(xl.sheet_names)}シート）")
    return _normalize_text("\n\n".join(sheets_text))

def extract_from_csv(p: Path, log) -> str:
    df = pd.read_csv(p, dtype=str, keep_default_na=False)
    log("  - CSV 読み取り ✅")
    return _normalize_text(df.to_csv(index=False))

def extract_from_txt(p: Path, log) -> str:
    log("  - TXT 読み取り ✅")
    return _normalize_text(_read_text_file(p))

# -------------------------
# UI（docs配下の doc*/text* をプルダウン）
# -------------------------
st.title("🧰 フォルダ一括テキスト化（PDF/画像/Office/CSV/TXT）")

with st.sidebar:
    st.subheader("ルートフォルダの選択")
    root = st.text_input("ルート（doc*/text* を含むフォルダ）", value="docs")
    root_path = Path(root)

    # docs配下の doc* / text* を列挙
    doc_candidates = []
    text_candidates = []
    if root_path.exists():
        for p in sorted([x for x in root_path.iterdir() if x.is_dir()]):
            name = p.name
            if name.lower().startswith("doc"):
                doc_candidates.append(name)
            if name.lower().startswith("text"):
                text_candidates.append(name)

    if not doc_candidates:
        st.warning("doc* フォルダが見つかりません。例: docs/doc, docs/doc2")
    if not text_candidates:
        st.info("text* フォルダが見つかりません。必要に応じて新規作成されます。")

    st.subheader("入出力のマッピング")
    sel_doc = st.selectbox("入力（doc*）", options=doc_candidates or ["(なし)"])
    # 接尾辞を抽出（例: doc2 -> 2 / docA -> A / doc -> ""）
    def suffix_of(name: str) -> str:
        return name[3:]  # "doc" の後ろ全部
    # doc* と同じ接尾辞を持つ text* があれば自動で選択
    def suggest_text(doc_name: str) -> str | None:
        suf = suffix_of(doc_name)
        candidates = [t for t in text_candidates if t[4:] == suf]  # "text"の後ろ
        return candidates[0] if candidates else (text_candidates[0] if text_candidates else None)

    suggested = suggest_text(sel_doc) if doc_candidates else None
    sel_text = st.selectbox("出力（text*）", options=(text_candidates or ["(新規作成)"]), index=(text_candidates.index(suggested) if suggested in text_candidates else 0 if text_candidates else 0))

    # 実際の入出力パス
    in_dir = (root_path / sel_doc) if doc_candidates else root_path / "doc"
    out_dir = (root_path / sel_text) if text_candidates else root_path / "text"

    st.caption(f"入力: `{in_dir}` / 出力: `{out_dir}`")

    st.subheader("スキャン範囲・上書き")
    recursive = st.checkbox("サブフォルダも含める", value=True)
    overwrite = st.checkbox("既存の .txt を上書きする", value=False)

    st.subheader("更新日時フィルタ")
    recent_days = st.number_input("直近N日以内のみ（0で無効）", min_value=0, value=0, step=1)

    st.subheader("拡張子の選択")
    ALL_EXTS = [
        "pdf", "jpg", "jpeg", "png", "tif", "tiff", "bmp", "heic",
        "docx", "pptx", "xlsx", "csv", "txt",
    ]
    selected_exts = st.multiselect("対象拡張子", ALL_EXTS, default=ALL_EXTS)

    st.subheader("OCR設定（PDF/画像）")
    lang = st.selectbox("言語", ["jpn", "jpn+eng", "eng"], index=0)
    dpi = st.number_input("OCR用 dpi（PDF→画像化）", min_value=100, max_value=600, value=300, step=50)
    psm = st.selectbox("Tesseract --psm", ["3", "4", "6", "11", "12", "13"], index=2)
    oem = st.selectbox("Tesseract --oem", ["0", "1", "2", "3"], index=3)
    min_chars = st.number_input("min_chars（PDFのテキスト層不足判定）", min_value=0, value=80, step=10)
    ocr_config = f"--psm {psm} --oem {oem}"

    tesseract_cmd = st.text_input("tesseract のパス（任意）", value="")
    if tesseract_cmd.strip():
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd.strip()

st.write("**開始**を押すと、選択した doc* の内容をテキスト化し、選択した text* に同じ相対パスで `.txt` を保存します。既存はスキップ（上書きON可）。")

start = st.button("変換を開始", type="primary")
log_box = st.container()
progress = st.progress(0, text="待機中…")

def log_line(msg: str):
    log_box.write(msg)

def should_pick(p: Path) -> bool:
    ext = p.suffix.lower().lstrip(".")
    if ext not in selected_exts:
        return False
    if recent_days > 0:
        threshold = datetime.now() - timedelta(days=recent_days)
        mtime = datetime.fromtimestamp(p.stat().st_mtime)
        if mtime < threshold:
            return False
    return True

if start:
    base_in = Path(in_dir)
    base_out = Path(out_dir)
    if not base_in.exists():
        st.error(f"入力フォルダが見つかりません: {base_in.resolve()}")
        st.stop()
    base_out.mkdir(parents=True, exist_ok=True)

    files = list(base_in.rglob("*") if recursive else base_in.glob("*"))
    targets = [p for p in files if p.is_file() and should_pick(p)]
    total = len(targets)

    log_line(f"📂 対象ファイル: {total} 件（{base_in.resolve()}）")
    if total == 0:
        st.warning("条件に合致するファイルがありません。")
        st.stop()

    done = 0
    for idx, src in enumerate(targets, start=1):
        rel = src.relative_to(base_in)
        out_path = base_out / rel.with_suffix(".txt")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if out_path.exists() and not overwrite:
            log_line(f"[{idx}/{total}] ⏭ スキップ（既存）: {out_path}")
            done += 1
            progress.progress(done / total, text=f"{done}/{total}")
            continue

        log_line(f"[{idx}/{total}] 変換開始: {src} → {out_path}")
        try:
            ext = src.suffix.lower().lstrip(".")
            text = ""

            if ext == "pdf":
                text = extract_from_pdf(src, lang=lang, min_chars=min_chars, dpi=dpi, ocr_config=ocr_config, log=log_line)
            elif ext in ("jpg", "jpeg", "png", "tif", "tiff", "bmp", "heic"):
                if ext == "heic" and not HAS_HEIF:
                    log_line("  - HEICはpillow-heif未導入のためスキップ（pip install pillow-heif）")
                    raise RuntimeError("HEIC未対応")
                text = extract_from_image(src, lang=lang, ocr_config=ocr_config, log=log_line)
            elif ext == "docx":
                text = extract_from_docx(src, log=log_line)
            elif ext == "pptx":
                if not HAS_PPTX:
                    log_line("  - python-pptx未導入のためスキップ（pip install python-pptx）")
                    raise RuntimeError("pptx未対応")
                text = extract_from_pptx(src, log=log_line)
            elif ext == "xlsx":
                text = extract_from_excel(src, log=log_line)
            elif ext == "csv":
                text = extract_from_csv(src, log=log_line)
            elif ext == "txt":
                text = extract_from_txt(src, log=log_line)
            else:
                log_line(f"  - 未対応拡張子: .{ext}")
                raise RuntimeError(f"未対応拡張子 .{ext}")

            out_path.write_text(text, encoding="utf-8")
            log_line(f" ✅ 完了: {out_path}")
        except Exception as e:
            log_line(f" ❌ 失敗: {src} / {e}")

        done += 1
        progress.progress(done / total, text=f"{done}/{total}")

    progress.empty()
    st.success("🎉 全ての処理が完了しました。")
