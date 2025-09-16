# pages/05_Text_Search.py
from pathlib import Path
from dataclasses import dataclass
from typing import Iterable, List, Tuple
import re
import html
import pandas as pd
import streamlit as st

st.set_page_config(page_title="テキスト検索（text* フォルダー選択）", page_icon="🔎", layout="wide")

# -------------------------
# 便利関数
# -------------------------
def read_text_with_fallback(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return p.read_text(encoding="cp932", errors="ignore")

@dataclass
class Hit:
    file: str
    line_no: int
    line_text: str
    ctx_before: str
    ctx_after: str

def build_matcher(query: str, *, regex: bool, case_sensitive: bool, whole_word: bool, logic_and: bool):
    flags = 0 if case_sensitive else re.IGNORECASE

    if regex:
        pattern = re.compile(query, flags)
        def match_fn(s: str) -> bool:
            return pattern.search(s) is not None
        def highlight_fn(s: str) -> str:
            return pattern.sub(lambda m: f"<mark>{html.escape(m.group(0))}</mark>", s)
        return match_fn, highlight_fn

    words = [w for w in re.split(r"\s+", query.strip()) if w]
    if not words:
        def _false(_s: str) -> bool: return False
        def _identity(s: str) -> str: return html.escape(s)
        return _false, _identity

    patterns = []
    for w in words:
        w_esc = re.escape(w)
        if whole_word:
            pat = re.compile(rf"\b{w_esc}\b", flags)
        else:
            pat = re.compile(w_esc, flags)
        patterns.append(pat)

    def match_fn(s: str) -> bool:
        if logic_and:
            return all(p.search(s) for p in patterns)
        else:
            return any(p.search(s) for p in patterns)

    def highlight_fn(s: str) -> str:
        esc = html.escape(s)
        marks: List[Tuple[int,int]] = []
        for p in patterns:
            for m in p.finditer(s):
                marks.append((m.start(), m.end()))
        if not marks:
            return esc
        marks.sort()
        merged = []
        cs, ce = marks[0]
        for s0, e0 in marks[1:]:
            if s0 <= ce:
                ce = max(ce, e0)
            else:
                merged.append((cs, ce))
                cs, ce = s0, e0
        merged.append((cs, ce))
        out = []
        last = 0
        for s0, e0 in merged:
            out.append(html.escape(s[last:s0]))
            out.append("<mark>")
            out.append(html.escape(s[s0:e0]))
            out.append("</mark>")
            last = e0
        out.append(html.escape(s[last:]))
        return "".join(out)

    return match_fn, highlight_fn

def search_in_file(p: Path, match_fn, *, context_before: int = 0, context_after: int = 0) -> Iterable[Hit]:
    text = read_text_with_fallback(p)
    lines = text.splitlines()
    n = len(lines)
    for i, line in enumerate(lines, start=1):
        if match_fn(line):
            b_start = max(1, i - context_before)
            a_end   = min(n, i + context_after)
            before = "\n".join(lines[b_start-1:i-1]) if context_before else ""
            after  = "\n".join(lines[i:a_end])      if context_after  else ""
            yield Hit(
                file=str(p),
                line_no=i,
                line_text=line,
                ctx_before=before,
                ctx_after=after,
            )

# -------------------------
# UI
# -------------------------
st.title("🔎 text* フォルダーのテキスト検索")

with st.sidebar:
    st.subheader("検索対象フォルダ")
    root = st.text_input("ルート（例: docs）", value="docs")
    root_path = Path(root)

    text_candidates = []
    if root_path.exists():
        for p in sorted([x for x in root_path.iterdir() if x.is_dir()]):
            if p.name.lower().startswith("text"):
                text_candidates.append(p.name)

    if not text_candidates:
        st.error("text* フォルダが見つかりません。例: docs/text, docs/text2")
        st.stop()

    sel_text = st.selectbox("検索対象（text*）", options=text_candidates)
    base_dir = root_path / sel_text

    recursive = st.checkbox("サブフォルダも含める", value=True)
    only_ext = st.text_input("対象拡張子（カンマ区切り）", value="txt,log,md")

    st.subheader("検索クエリ")
    query = st.text_input("キーワード", value="")
    regex = st.checkbox("正規表現", value=False)
    case_sensitive = st.checkbox("大文字小文字を区別", value=False)
    whole_word = st.checkbox("単語全体に一致", value=False)

    col1, col2 = st.columns(2)
    with col1:
        logic_and = st.radio("複数語の結合", ["AND", "OR"], horizontal=True, index=0) == "AND"
    with col2:
        before = st.number_input("前コンテキスト行", min_value=0, value=0, step=1)
        after  = st.number_input("後コンテキスト行", min_value=0, value=0, step=1)

    st.subheader("表示設定")
    max_results = st.number_input("最大件数", min_value=1, value=5000, step=100)
    highlight = st.checkbox("ハイライトを有効化（上位のみ）", value=True)

# -------------------------
# 実行
# -------------------------
if st.button("検索を実行", type="primary"):
    if not base_dir.exists():
        st.error(f"フォルダーが見つかりません: {base_dir.resolve()}")
        st.stop()

    exts = {e.strip().lower().lstrip(".") for e in only_ext.split(",") if e.strip()} if only_ext.strip() else None
    it = base_dir.rglob("*") if recursive else base_dir.glob("*")
    files = [p for p in it if p.is_file() and (exts is None or p.suffix.lower().lstrip(".") in exts)]

    st.write(f"対象ファイル数: **{len(files)}**")
    if not files:
        st.stop()

    match_fn, highlight_fn = build_matcher(
        query=query,
        regex=regex,
        case_sensitive=case_sensitive,
        whole_word=whole_word,
        logic_and=logic_and,
    )

    hits: List[Hit] = []
    for p in files:
        for h in search_in_file(p, match_fn, context_before=before, context_after=after):
            hits.append(h)
            if len(hits) >= max_results:
                break
        if len(hits) >= max_results:
            break

    st.write(f"ヒット件数（最大 {max_results:,} 件まで）: **{len(hits)}**")

    if hits:
        df = pd.DataFrame([{
            "file": str(Path(h.file).relative_to(base_dir)),
            "line_no": h.line_no,
            "line_text": h.line_text,
            "context_before": h.ctx_before,
            "context_after": h.ctx_after,
        } for h in hits])

        st.dataframe(
            df[["file", "line_no", "line_text"]],
            use_container_width=True,
            height=min(600, 34 * (len(df) + 1))
        )

        st.download_button(
            "CSV ダウンロード（全列）",
            data=df.to_csv(index=False),
            file_name="search_results.csv",
            mime="text/csv",
        )

        if highlight:
            st.markdown("#### 🔦 ハイライト付きプレビュー（上位50件）")
            for i, h in enumerate(hits[:50], start=1):
                rel = str(Path(h.file).relative_to(base_dir))
                st.markdown(
                    f"<div><code>{html.escape(rel)}</code> : 行 {h.line_no}</div>"
                    f"<div style='white-space:pre-wrap;font-family:monospace'>"
                    f"{highlight_fn(h.line_text)}</div>",
                    unsafe_allow_html=True,
                )
                if before or after:
                    if before:
                        st.markdown(
                            f"<details><summary>前コンテキスト</summary>"
                            f"<pre>{html.escape(h.ctx_before)}</pre></details>",
                            unsafe_allow_html=True,
                        )
                    if after:
                        st.markdown(
                            f"<details><summary>後コンテキスト</summary>"
                            f"<pre>{html.escape(h.ctx_after)}</pre></details>",
                            unsafe_allow_html=True,
                        )
                st.markdown("---")
    else:
        st.info("該当なしでした。")

else:
    st.info("検索条件を設定して「検索を実行」を押してください。")
