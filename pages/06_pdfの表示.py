# pages/06_PDF_ImagePreview.py
from pathlib import Path
import io
import streamlit as st
from PIL import Image

st.set_page_config(page_title="PDFプレビュー（画像レンダリング）", page_icon="🖼️", layout="wide")

st.title("🖼️ PDF プレビュー（画像として表示）")
st.caption("画像ベースのPDFでも確実に表示できます。Poppler が必要です。")

# 依存チェック
try:
    from pdf2image import convert_from_path
    HAS_PDF2IMAGE = True
except Exception:
    HAS_PDF2IMAGE = False

with st.sidebar:
    st.subheader("入力")
    root = st.text_input("ルートフォルダ", value="docs")
    recursive = st.checkbox("サブフォルダも含める", value=True)

    st.subheader("表示設定")
    dpi = st.number_input("レンダリング DPI", min_value=72, max_value=600, value=200, step=10)
    max_pages = st.number_input("最大表示ページ数（0=制限なし）", min_value=0, max_value=200, value=0, step=1)
    start_page = st.number_input("開始ページ(1〜)", min_value=1, value=1, step=1)

    st.subheader("環境設定")
    poppler_path = st.text_input("poppler_path（Windows 等）", value="")
    st.caption("例: C:/Program Files/poppler-24.02.0/Library/bin")

# ファイル選択orアップロード
left, right = st.columns(2)
with left:
    st.markdown("**📁 フォルダから選ぶ**")
    pdf_list = []
    rp = Path(root)
    if rp.exists():
        it = rp.rglob("*.pdf") if recursive else rp.glob("*.pdf")
        pdf_list = [str(p) for p in sorted(it)]
    selected = st.selectbox("PDFファイルを選択", options=pdf_list, index=0 if pdf_list else None, placeholder="見つかったPDFが並びます")

with right:
    st.markdown("**⬆️ アップロードして表示**")
    uploaded = st.file_uploader("PDFをドロップ (任意)", type=["pdf"])

def render_pdf_to_images(pdf_path: Path | None, pdf_bytes: bytes | None):
    kwargs = dict(dpi=int(dpi))
    if poppler_path.strip():
        kwargs["poppler_path"] = poppler_path.strip()

    if pdf_bytes is not None:
        # BytesIOは一部環境で未対応 → 一時ファイル経由が堅実
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=True) as tmp:
            tmp.write(pdf_bytes)
            tmp.flush()
            return convert_from_path(tmp.name, **kwargs)
    else:
        return convert_from_path(str(pdf_path), **kwargs)

def show_images(imgs):
    # 開始・終了ページ計算
    s = int(start_page)
    e = len(imgs)
    if max_pages and s - 1 + max_pages < e:
        e = s - 1 + max_pages
    s = max(1, min(s, len(imgs)))
    subset = imgs[s-1:e]

    st.info(f"表示範囲: {s}〜{e} / 全{len(imgs)}ページ  |  DPI={dpi}")
    for i, img in enumerate(subset, start=s):
        st.image(img, caption=f"Page {i}", use_column_width=True)

# 実行
if not HAS_PDF2IMAGE:
    st.error("pdf2image が未導入です。`pip install pdf2image` の上、OSに Poppler をインストールしてください。"
             "（macOS: `brew install poppler` / Ubuntu: `sudo apt-get install poppler-utils`）")
else:
    if uploaded is not None:
        st.success(f"アップロード: {uploaded.name}")
        try:
            imgs = render_pdf_to_images(None, uploaded.read())
            show_images(imgs)
        except Exception as e:
            st.error(f"画像レンダリング中にエラー: {e}")
    elif selected:
        p = Path(selected)
        if p.exists():
            st.info(f"選択中: `{p}`")
            try:
                imgs = render_pdf_to_images(p, None)
                show_images(imgs)
            except Exception as e:
                st.error(f"画像レンダリング中にエラー: {e}")
        else:
            st.error("選択したパスのPDFが見つかりません。")
    else:
        st.info("左でPDFを選ぶか、右でアップロードしてください。")
