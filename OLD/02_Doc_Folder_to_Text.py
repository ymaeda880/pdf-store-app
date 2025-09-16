# pages/02_Doc_Folder_to_Text.py
import io
from pathlib import Path
import unicodedata
import streamlit as st
import pdfplumber
from pdf2image import convert_from_path
import pytesseract
from PIL import Image, ImageOps

st.set_page_config(page_title="DOC → TEXT 一括変換（ログ逐次表示）", page_icon="🗂️")

# -------------------------
# 変換ロジック（ログ対応）
# -------------------------
def _normalize_text(s: str) -> str:
    s = s.replace("\x0c", "")  # Tesseract の改ページ制御文字
    return unicodedata.normalize("NFKC", s)

def _preprocess_for_ocr(img: Image.Image) -> Image.Image:
    g = img.convert("L")
    g = ImageOps.autocontrast(g)
    return g

def convert_one_pdf_bytes_with_logs(
    pdf_bytes: bytes,
    *,
    lang: str,
    min_chars: int,
    dpi: int,
    ocr_config: str,
    log: callable,
) -> str:
    """
    1つのPDFバイト列を処理して、全文テキストを返す。
    log(msg: str) を使って進捗を逐次表示。
    """
    parts = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        num_pages = len(pdf.pages)
        log(f"  - ページ数: {num_pages}")

        for i, page in enumerate(pdf.pages, start=1):
            page_text = (page.extract_text() or "").strip()

            # しきい値＋行数で判定（見出しのみ誤判定対策）
            use_ocr = len(page_text) < min_chars
            if not use_ocr:
                lines = [ln for ln in page_text.splitlines() if ln.strip()]
                if len(lines) <= 2 and len(page_text) < (min_chars * 1.5):
                    use_ocr = True

            if use_ocr:
                # 対象ページのみ画像化してOCR（メモリ節約）
                try:
                    images = convert_from_path(
                        io.BytesIO(pdf_bytes),
                        dpi=dpi,
                        first_page=i,
                        last_page=i,
                    )
                except TypeError:
                    # 一部環境では BytesIO 未対応→一時ファイル化で回避
                    import tempfile
                    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=True) as tmp:
                        tmp.write(pdf_bytes)
                        tmp.flush()
                        images = convert_from_path(
                            tmp.name, dpi=dpi, first_page=i, last_page=i
                        )
                img = images[0]
                # 回転対策
                rot = (page.rotation or 0) % 360
                if rot:
                    img = img.rotate(-rot, expand=True)
                img = _preprocess_for_ocr(img)
                text = pytesseract.image_to_string(img, lang=lang, config=ocr_config)
                parts.append(_normalize_text(text))
                log(f"    - Page {i}/{num_pages}: OCRで抽出 🔍")
            else:
                parts.append(_normalize_text(page_text))
                log(f"    - Page {i}/{num_pages}: pdfplumberで抽出 ✅")

    return "\n".join(parts)

# -------------------------
# UI
# -------------------------
st.title("🗂️ DOC → TEXT 一括変換（フォルダ処理・ログ逐次表示）")

with st.sidebar:
    st.subheader("設定")
    in_dir = st.text_input("入力フォルダ", value="doc")
    out_dir = st.text_input("出力フォルダ", value="text")
    recursive = st.checkbox("サブフォルダも含める", value=True)
    overwrite = st.checkbox("既存の .txt を上書きする", value=False)

    lang = st.selectbox("OCR 言語 (Tesseract)", ["jpn", "jpn+eng", "eng"], index=0)
    min_chars = st.number_input("min_chars（テキスト層のしきい値）", min_value=0, value=80, step=10)
    dpi = st.number_input("OCR 用 dpi", min_value=100, max_value=600, value=300, step=50)
    psm = st.selectbox("Tesseract --psm", ["3", "4", "6", "11", "12", "13"], index=2)
    oem = st.selectbox("Tesseract --oem", ["0", "1", "2", "3"], index=3)
    ocr_config = f"--psm {psm} --oem {oem}"

    # 任意: 実行ファイルのパス指定
    tesseract_cmd = st.text_input("tesseract のパス（任意）", value="")
    if tesseract_cmd.strip():
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd.strip()

st.write("「開始」を押すと、`doc/` 内の PDF を走査して `text/` に `.txt` を保存します。既に `.txt` がある場合はスキップします。")

start = st.button("変換を開始", type="primary")

# ログ表示用のコンテナ（逐次追記）
log_box = st.container()
progress = st.progress(0, text="待機中…")

def log_line(msg: str):
    # 逐次追記
    log_box.write(msg)

if start:
    base_in = Path(in_dir)
    base_out = Path(out_dir)

    if not base_in.exists():
        st.error(f"入力フォルダが見つかりません: {base_in.resolve()}")
        st.stop()

    pdf_paths = list(base_in.rglob("*.pdf") if recursive else base_in.glob("*.pdf"))
    total = len(pdf_paths)
    log_line(f"📂 発見: {total} 件のPDF（{base_in.resolve()}）")

    if total == 0:
        st.warning("PDFが見つかりませんでした。")
        st.stop()

    done = 0
    for idx, pdf_path in enumerate(pdf_paths, start=1):
        rel = pdf_path.relative_to(base_in)
        out_path = base_out / rel.with_suffix(".txt")

        if out_path.exists() and not overwrite:
            log_line(f"[{idx}/{total}] ⏭ スキップ: {out_path}")
            done += 1
            progress.progress(done / total, text=f"進行中… {done}/{total}")
            continue

        log_line(f"[{idx}/{total}] 変換開始: {pdf_path} → {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            pdf_bytes = pdf_path.read_bytes()
            text = convert_one_pdf_bytes_with_logs(
                pdf_bytes,
                lang=lang,
                min_chars=min_chars,
                dpi=dpi,
                ocr_config=ocr_config,
                log=log_line,
            )
            out_path.write_text(text, encoding="utf-8")
            log_line(f" ✅ 完了: {out_path}")
        except Exception as e:
            log_line(f" ❌ 失敗: {pdf_path} / {e}")

        done += 1
        progress.progress(done / total, text=f"進行中… {done}/{total}")

    progress.empty()
    st.success("🎉 全ての処理が完了しました。")
