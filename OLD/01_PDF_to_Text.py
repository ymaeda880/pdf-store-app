# convert_doc_to_text.py
import io
from pathlib import Path
import unicodedata
import pdfplumber
from pdf2image import convert_from_path
import pytesseract
from PIL import Image, ImageOps

# 必要なら明示（例: macOS/Homebrew）
# pytesseract.pytesseract.tesseract_cmd = "/opt/homebrew/bin/tesseract"

INPUT_DIR = Path("doc")
OUTPUT_DIR = Path("text")

# しきい値やOCR設定（必要に応じて調整）
LANG = "jpn"          # 例: "jpn+eng"
MIN_CHARS = 80        # テキスト層がこの文字数未満ならOCR
DPI = 300
OCR_CONFIG = "--psm 6 --oem 3"  # 段組多め: psm=4 / 単純: psm=6

def _normalize_text(s: str) -> str:
    s = s.replace("\x0c", "")  # Tesseract の改ページ制御文字
    return unicodedata.normalize("NFKC", s)

def _preprocess_for_ocr(img: Image.Image) -> Image.Image:
    g = img.convert("L")
    g = ImageOps.autocontrast(g)
    return g

def convert_one_pdf_bytes(pdf_bytes: bytes, filename_for_log: str) -> str:
    """
    1つのPDFバイト列を処理して、全文テキストを返す。
    """
    parts = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        num_pages = len(pdf.pages)
        for i, page in enumerate(pdf.pages, start=1):
            text = (page.extract_text() or "").strip()

            # テキスト層が少ない/ヘッダだけなどの場合はOCRへ
            use_ocr = len(text) < MIN_CHARS
            if not use_ocr:
                lines = [ln for ln in text.splitlines() if ln.strip()]
                if len(lines) <= 2 and len(text) < (MIN_CHARS * 1.5):
                    use_ocr = True

            if use_ocr:
                # 対象ページのみ画像化してOCR（メモリ節約）
                try:
                    images = convert_from_path(
                        io.BytesIO(pdf_bytes),
                        dpi=DPI,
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
                            tmp.name, dpi=DPI, first_page=i, last_page=i
                        )
                img = images[0]
                # 回転対策
                rot = (page.rotation or 0) % 360
                if rot:
                    img = img.rotate(-rot, expand=True)
                img = _preprocess_for_ocr(img)
                text = pytesseract.image_to_string(img, lang=LANG, config=OCR_CONFIG)

            parts.append(_normalize_text(text))

    return "\n".join(parts)

def main():
    if not INPUT_DIR.exists():
        print(f"❌ 入力フォルダが見つかりません: {INPUT_DIR.resolve()}")
        return

    pdfs = list(INPUT_DIR.rglob("*.pdf"))
    print(f"📂 発見: {len(pdfs)} 件のPDF（{INPUT_DIR.resolve()}）")

    for idx, pdf_path in enumerate(pdfs, start=1):
        rel = pdf_path.relative_to(INPUT_DIR)
        out_path = OUTPUT_DIR / rel.with_suffix(".txt")
        if out_path.exists():
            print(f"[{idx}/{len(pdfs)}] ⏭ スキップ: {out_path}")
            continue

        print(f"[{idx}/{len(pdfs)}] 変換: {pdf_path} → {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            pdf_bytes = pdf_path.read_bytes()
            text = convert_one_pdf_bytes(pdf_bytes, str(pdf_path))
            out_path.write_text(text, encoding="utf-8")
            print(f" ✅ 完了: {out_path}")
        except Exception as e:
            print(f" ❌ 失敗: {pdf_path} / {e}")

    print("🎉 全ての処理が完了しました。")

if __name__ == "__main__":
    main()
