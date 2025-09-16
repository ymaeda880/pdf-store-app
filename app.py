# streamlit_app.py
import io
from pathlib import Path
import streamlit as st

st.set_page_config(page_title="PDF → Text Toolkit", page_icon="📄", layout="centered")

st.title("📄 PDF → Text Toolkit")
st.write(
    "左の **pages/** にあるツールを使えます。まずは "
    "**「01_PDF_to_Text」** からどうぞ。"
)

# --- 簡単な環境チェック（任意） ---
with st.expander("🔧 環境チェック（任意で確認）", expanded=False):
    import sys
    st.write(f"- Python: `{sys.version.split()[0]}`")
    try:
        import pdfplumber, pdf2image, pytesseract, PIL  # noqa: F401
        st.success("必要なPythonパッケージは import 成功 ✅")
    except Exception as e:
        st.error(f"パッケージ import でエラー: {e}")
        st.info("`pip install streamlit pdfplumber pdf2image pillow pytesseract` を実行してください。")

    # tesseract の場所（見つからなくても致命的ではない）
    import pytesseract
    tesseract_path = pytesseract.pytesseract.tesseract_cmd or "(OSのPATHから探索)"
    st.write(f"- Tesseract: `{tesseract_path}`")
    st.caption("mac: `brew install tesseract poppler` / Win: Tesseract & Poppler を導入")

# --- ページリンク（Streamlit 1.25+ の st.page_link が使えます） ---
st.subheader("📚 ツール一覧")
# st.page_link("03_ファイルのテキスト変換.py", label="03_ファイルのテキスト変換", icon="📝")

st.divider()
st.caption(
    "ヒント: 段組みが多い文書 → psm=4 / 単純レイアウト → psm=6。"
    " 英数混在が多い資料は `jpn+eng` が有効です。"
)
