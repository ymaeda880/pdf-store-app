# pages/04_List_Folders.py
from pathlib import Path
from datetime import datetime
import base64
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

# ---- PDF/画像/OCR プレビュー用 ----
try:
    import pdfplumber
    HAS_PDFPLUMBER = True
except Exception:
    HAS_PDFPLUMBER = False

from PIL import Image, ImageOps

try:
    from pdf2image import convert_from_path
    HAS_PDF2IMAGE = True
except Exception:
    HAS_PDF2IMAGE = False

try:
    import pytesseract
    HAS_TESS = True
except Exception:
    HAS_TESS = False

st.set_page_config(page_title="フォルダー内容リスト（doc*/text* 選択）", page_icon="🗂️")

st.title("🗂️ フォルダー内容リスト（doc*/text* 選択）")
st.caption("ルート配下の doc*/text* をプルダウンで選択し、それぞれの内容を一覧・CSVダウンロード & クリックでプレビューできます。")

# -------------------------
# ルート & 候補列挙
# -------------------------
with st.sidebar:
    root = st.text_input("ルートフォルダ（doc*/text* を含む）", value="docs")
    root_path = Path(root)

    # doc*/text* を列挙
    doc_candidates, text_candidates = [], []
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
        st.info("text* フォルダが見つかりません。必要に応じて作成してください。")

    # 接尾辞一致で text* をサジェスト（doc2 -> text2 等）
    def suffix_of_doc(name: str) -> str:
        return name[3:]

    def suggest_text(doc_name: str) -> str | None:
        suf = suffix_of_doc(doc_name)
        matches = [t for t in text_candidates if t[4:] == suf]
        return matches[0] if matches else (text_candidates[0] if text_candidates else None)

    sel_doc = st.selectbox("入力（doc*）", options=(doc_candidates or ["(なし)"]))
    suggested = suggest_text(sel_doc) if doc_candidates else None
    sel_text = st.selectbox(
        "出力（text*）",
        options=(text_candidates or ["(なし)"]),
        index=(text_candidates.index(suggested) if suggested in text_candidates else 0 if text_candidates else 0),
    )

    recursive = st.checkbox("サブフォルダも含める（再帰）", value=True)
    show_hidden = st.checkbox("ドットファイル（隠しファイル）も表示", value=False)

    st.markdown("---")
    st.subheader("🔎 プレビュー設定")
    preview_mode = st.selectbox(
        "モード",
        ["自動（テキスト層→OCR）", "テキスト層のみ", "OCR", "ページ画像", "PDF埋め込み（ブラウザ表示）"],
        index=0,
        help="PDF/画像のプレビュー方法を選択"
    )
    preview_pages = st.number_input("プレビューするページ数（PDF）", min_value=1, max_value=20, value=3, step=1)

    # OCR関連
    lang = st.selectbox("OCR 言語", ["jpn", "jpn+eng", "eng"], index=0)
    psm = st.selectbox("Tesseract --psm", ["3", "4", "6", "11", "12", "13"], index=2)
    oem = st.selectbox("Tesseract --oem", ["0", "1", "2", "3"], index=3)
    dpi = st.number_input("PDF→画像化のDPI（OCR/画像）", min_value=100, max_value=600, value=300, step=50)
    ocr_config = f"--psm {psm} --oem {oem}"

    tess_path = st.text_input("tesseract のパス（任意）", value="")
    if tess_path.strip() and HAS_TESS:
        pytesseract.pytesseract.tesseract_cmd = tess_path.strip()

    # 自動モードの補助表示（画像も併記）
    auto_show_images = st.checkbox("自動モードでページ画像も表示する", value=True)

    # ライブラリの注意
    if preview_mode in ("自動（テキスト層→OCR）", "OCR", "ページ画像", "PDF埋め込み（ブラウザ表示）") and not HAS_PDF2IMAGE:
        st.warning("pdf2image が未導入のため、PDFのOCR/画像/埋め込み補助は一部無効です（pip install pdf2image / OSにPoppler必要）")
    if preview_mode in ("自動（テキスト層→OCR）", "OCR") and not HAS_TESS:
        st.warning("pytesseract が未導入のため、OCRプレビューは無効です（pip install pytesseract / OSにTesseract必要）")

# 実パス
in_dir = (root_path / sel_doc) if sel_doc and sel_doc != "(なし)" else None
out_dir = (root_path / sel_text) if sel_text and sel_text != "(なし)" else None
st.caption(f"入力: `{in_dir}` / 出力: `{out_dir}`")

# -------------------------
# 一覧関数
# -------------------------
def list_files(base: Path, recursive: bool, include_hidden: bool) -> pd.DataFrame:
    if not base or not base.exists():
        st.error(f"フォルダーが見つかりません: {base}")
        return pd.DataFrame(columns=["path", "name", "ext", "size_bytes", "modified"])
    it = base.rglob("*") if recursive else base.glob("*")
    rows = []
    for p in it:
        if not p.is_file():
            continue
        if (not include_hidden) and any(part.startswith(".") for part in p.relative_to(base).parts):
            continue
        stat = p.stat()
        rows.append({
            "path": str(p.relative_to(base)),
            "name": p.name,
            "ext": p.suffix.lower().lstrip("."),
            "size_bytes": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "abs_path": str(p.resolve()),
        })
    df = pd.DataFrame(rows).sort_values(["ext", "path"]).reset_index(drop=True)
    return df

# -------------------------
# プレビュー用ユーティリティ
# -------------------------
TEXT_LIKE = {"txt", "log", "md", "csv", "json", "yml", "yaml"}
IMG_EXTS  = {"jpg", "jpeg", "png", "tif", "tiff", "bmp", "gif"}

def _preprocess_for_ocr(img: Image.Image) -> Image.Image:
    g = img.convert("L")
    g = ImageOps.autocontrast(g)
    return g

def _preview_text_file(p: Path, max_chars: int = 20000):
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = p.read_text(encoding="cp932", errors="ignore")
    if len(text) > max_chars:
        st.caption(f"先頭 {max_chars:,} 文字のみ表示（全 {len(text):,} 文字）")
        text = text[:max_chars] + "\n…(truncated)…"
    st.code(text, language=None)

def _preview_pdf_textlayer(p: Path, pages: int):
    if not HAS_PDFPLUMBER:
        st.error("pdfplumber が未導入のためテキスト層プレビューは無効です。")
        return False
    ok = False
    parts = []
    with pdfplumber.open(str(p)) as pdf:
        n = min(pages, len(pdf.pages))
        for i in range(n):
            t = (pdf.pages[i].extract_text() or "").strip()
            parts.append(f"[Page {i+1}]\n{t if t else '（テキスト層なし）'}")
            if t:
                ok = True
    st.code("\n\n".join(parts), language=None)
    return ok

def _preview_pdf_ocr(p: Path, pages: int, dpi: int, lang: str, ocr_config: str):
    if not (HAS_PDF2IMAGE and HAS_TESS):
        st.error("pdf2image / pytesseract が未導入のため OCR プレビューは無効です。")
        return
    imgs = convert_from_path(str(p), dpi=dpi, first_page=1, last_page=pages)
    parts = []
    for i, img in enumerate(imgs, start=1):
        img2 = _preprocess_for_ocr(img)
        txt = pytesseract.image_to_string(img2, lang=lang, config=ocr_config)
        parts.append(f"[Page {i} / OCR]\n{txt.strip()}")
    st.code("\n\n".join(parts), language=None)

def _preview_pdf_images(p: Path, pages: int, dpi: int):
    if not HAS_PDF2IMAGE:
        st.error("pdf2image が未導入のため 画像プレビューは無効です。")
        return
    imgs = convert_from_path(str(p), dpi=dpi, first_page=1, last_page=pages)
    st.image(imgs, caption=[f"Page {i}" for i in range(1, len(imgs)+1)], use_column_width=True)

def _preview_pdf_embed(p: Path, height: int = 700, label: str = "🔎 PDF埋め込み表示"):
    """
    PDFを<embed>で埋め込み。expander内に入れて空白領域が常時出ないようにする。
    """
    try:
        data = p.read_bytes()
        b64 = base64.b64encode(data).decode("utf-8")
        pdf_html = f"""
        <embed
            src="data:application/pdf;base64,{b64}"
            type="application/pdf"
            width="100%"
            height="{height}"
        />
        """
        with st.expander(label, expanded=False):
            components.html(pdf_html, height=height, scrolling=True)
            st.download_button("📥 このPDFをダウンロード", data=data, file_name=p.name, mime="application/pdf")
    except Exception as e:
        st.error(f"PDF埋め込み表示でエラー: {e}")

def _preview_image_file(p: Path, dpi: int, lang: str, ocr_config: str):
    try:
        img = Image.open(p)
        st.image(img, caption=p.name, use_column_width=True)
        if HAS_TESS:
            txt = pytesseract.image_to_string(_preprocess_for_ocr(img), lang=lang, config=ocr_config)
            st.code(txt.strip(), language=None)
        else:
            st.info("pytesseract 未導入のため画像のOCRテキストは表示できません。")
    except Exception as e:
        st.error(f"画像プレビュー中にエラー: {e}")

def preview_file(path_str: str, *, mode: str, pages: int, dpi: int, lang: str, ocr_config: str, auto_show_images: bool=False) -> None:
    p = Path(path_str)
    ext = p.suffix.lower().lstrip(".")
    st.write(f"**プレビュー**: `{p}`")

    if ext in TEXT_LIKE:
        _preview_text_file(p)
        return

    if ext == "pdf":
        if mode == "テキスト層のみ":
            _preview_pdf_textlayer(p, pages)
        elif mode == "OCR":
            _preview_pdf_ocr(p, pages, dpi, lang, ocr_config)
        elif mode == "ページ画像":
            _preview_pdf_images(p, pages, dpi)
        elif mode == "PDF埋め込み（ブラウザ表示）":
            _preview_pdf_embed(p, height=900, label="🔎 PDF埋め込み（ブラウザ表示）")
        else:
            # 自動：まず確実に見えるページ画像
            if auto_show_images and HAS_PDF2IMAGE:
                st.markdown("##### 🖼 ページ画像プレビュー")
                _preview_pdf_images(p, pages, dpi)

            # テキスト層を試す（あるなら表示）
            has_text = _preview_pdf_textlayer(p, pages)

            # テキスト層が無い場合は、OCRを併記（環境が整っている時のみ）
            if not has_text:
                if HAS_TESS and HAS_PDF2IMAGE:
                    st.info("テキスト層が無いので OCR 結果を併記します。")
                    _preview_pdf_ocr(p, pages, dpi, lang, ocr_config)
                else:
                    st.info("テキスト層が無く、OCR用ライブラリ未導入のため文字抽出は省略しました。")

            # 最後に、必要なら埋め込み（expanderで折り畳み）
            _preview_pdf_embed(p, height=900, label="🔎 PDF埋め込み（必要時のみ展開）")
        return

    if ext in IMG_EXTS:
        _preview_image_file(p, dpi, lang, ocr_config)
        return

    st.info(f"プレビュー未対応の拡張子です（.{ext}）。必要であれば対応を追加できます。")

# -------------------------
# セッション状態の初期化
# -------------------------
if "preview_path" not in st.session_state:
    st.session_state.preview_path = None
if "show_doc" not in st.session_state:
    st.session_state.show_doc = False
if "show_text" not in st.session_state:
    st.session_state.show_text = False

# -------------------------
# 表示トグル + 一覧（縦並び・横長） + クリックプレビュー
# -------------------------

# --- doc* 側 ---
st.subheader("📂 選択した doc* の中身")
toggle_doc = st.toggle("doc* を表示/非表示", value=st.session_state.show_doc, key="toggle_doc")
st.session_state.show_doc = toggle_doc

if st.session_state.show_doc:
    df_doc = list_files(in_dir, recursive, show_hidden) if in_dir else pd.DataFrame()
    st.write(f"件数: **{len(df_doc)}**")
    if len(df_doc):
        st.dataframe(
            df_doc.drop(columns=["abs_path"]),
            use_container_width=True,
            height=min(700, 34 * (len(df_doc) + 1))
        )
        st.markdown("**👉 行のファイルをプレビュー：**")
        for _, r in df_doc.iterrows():
            col_btn, col_meta = st.columns([1, 6])
            with col_btn:
                if st.button(f"👁 {r['name']}", key=f"doc_preview_{r['path']}"):
                    st.session_state.preview_path = r["abs_path"]
            with col_meta:
                st.caption(f"{r['path']}  /  {r['size_bytes']} bytes  /  {r['modified']}")
        st.download_button(
            "CSVダウンロード（doc*）",
            data=df_doc.drop(columns=["abs_path"]).to_csv(index=False),
            file_name=f"{sel_doc or 'doc'}_list.csv",
            mime="text/csv",
            use_container_width=True,
        )
else:
    st.caption("トグルをONにすると一覧が表示されます。")

st.markdown("---")

# --- text* 側 ---
st.subheader("📝 選択した text* の中身")
toggle_text = st.toggle("text* を表示/非表示", value=st.session_state.show_text, key="toggle_text")
st.session_state.show_text = toggle_text

if st.session_state.show_text:
    df_text = list_files(out_dir, recursive, show_hidden) if out_dir else pd.DataFrame()
    st.write(f"件数: **{len(df_text)}**")
    if len(df_text):
        st.dataframe(
            df_text.drop(columns=["abs_path"]),
            use_container_width=True,
            height=min(700, 34 * (len(df_text) + 1))
        )
        st.markdown("**👉 行のファイルをプレビュー：**")
        for _, r in df_text.iterrows():
            col_btn, col_meta = st.columns([1, 6])
            with col_btn:
                if st.button(f"👁 {r['name']}", key=f"text_preview_{r['path']}"):
                    st.session_state.preview_path = r["abs_path"]
            with col_meta:
                st.caption(f"{r['path']}  /  {r['size_bytes']} bytes  /  {r['modified']}")
        st.download_button(
            "CSVダウンロード（text*）",
            data=df_text.drop(columns=["abs_path"]).to_csv(index=False),
            file_name=f"{sel_text or 'text'}_list.csv",
            mime="text/csv",
            use_container_width=True,
        )
else:
    st.caption("トグルをONにすると一覧が表示されます。")

st.markdown("---")

# -------------------------
# プレビュー表示パネル（下部に固定）
# -------------------------
st.header("🔎 プレビュー")
if st.session_state.preview_path:
    preview_file(
        st.session_state.preview_path,
        mode=preview_mode,
        pages=int(preview_pages),
        dpi=int(dpi),
        lang=lang,
        ocr_config=ocr_config,
        auto_show_images=auto_show_images,
    )
else:
    st.caption("ファイル名左の「👁 プレビューボタン」を押すと内容を表示します。")
