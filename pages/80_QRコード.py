# pages/QR_From_URL.py
# ------------------------------------------------------------
# 🌐 URL → QRコード（表示・PNG/SVGダウンロード・ロゴ合成オプション）
# 使い方:
#   streamlit run app.py などでこのページを開くか、
#   単体で実行するなら: streamlit run pages/QR_From_URL.py
# 依存:
#   pip install streamlit qrcode[pil] pillow validators
#   （SVGも出したい場合は: pip install qrcode[pil] svgwrite）
# ------------------------------------------------------------
import io
from typing import Tuple
import streamlit as st
from PIL import Image, ImageOps
import qrcode
import qrcode.image.svg as qrcode_svg
import validators

st.set_page_config(page_title="URL→QRコード", page_icon="🔳", layout="centered")
st.title("🔳 URL から QR コードを生成")

with st.expander("オプション", expanded=True):
    url = st.text_input("URL", placeholder="https://example.com")
    col1, col2 = st.columns(2)
    with col1:
        size_px = st.slider("画像サイズ（ピクセル）", 128, 2048, 512, step=32)
        border = st.slider("枠（border）", 0, 10, 4)
        dark_color = st.color_picker("QR前景色", "#000000")
    with col2:
        ec_level = st.selectbox(
            "誤り訂正レベル（高いほど復元に強いがデータ量は減る）",
            ["M(15%)", "L(7%)", "Q(25%)", "H(30%)"], index=0
        )
        box_size = st.slider("モジュールの大きさ（box_size）", 2, 20, 10)
        light_color = st.color_picker("背景色", "#FFFFFF")

    add_https = st.checkbox("URL が http/https で始まらなければ https:// を付与", True)
    logo_file = st.file_uploader("ロゴ画像（中央に小さく合成・任意）", type=["png", "jpg", "jpeg", "webp"])
    logo_scale = st.slider("ロゴの相対サイズ（QRに対する割合）", 5, 35, 18)

def _normalize_url(u: str, add_scheme: bool) -> str:
    u = (u or "").strip()
    if add_scheme and u and not u.lower().startswith(("http://", "https://")):
        u = "https://" + u
    return u

def _ec_from_label(label: str):
    # "M(15%)" → qrcode.constants.ERROR_CORRECT_M
    from qrcode.constants import ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q, ERROR_CORRECT_H
    if label.startswith("L"): return ERROR_CORRECT_L
    if label.startswith("M"): return ERROR_CORRECT_M
    if label.startswith("Q"): return ERROR_CORRECT_Q
    return ERROR_CORRECT_H

def generate_qr_pil(data: str, ec, box_size: int, border: int,
                    fill_color: str, back_color: str, size_px: int) -> Image.Image:
    qr = qrcode.QRCode(
        version=None,  # 自動
        error_correction=ec,
        box_size=box_size,
        border=border,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img: Image.Image = qr.make_image(fill_color=fill_color, back_color=back_color).convert("RGBA")
    # 指定ピクセルにリサイズ（等倍/補間）
    img = img.resize((size_px, size_px), Image.NEAREST)
    return img

def overlay_logo(base_img: Image.Image, logo_img: Image.Image, scale_percent: int) -> Image.Image:
    if logo_img.mode != "RGBA":
        logo_img = logo_img.convert("RGBA")
    # 角丸+余白（視認性UP）
    logo_img = ImageOps.contain(logo_img, (base_img.width, base_img.height))
    w = h = int(min(base_img.size) * (scale_percent / 100.0))
    logo_img = logo_img.resize((w, h), Image.LANCZOS)
    # 角丸マスク
    radius = max(8, w // 6)
    mask = Image.new("L", (w, h), 0)
    corner = Image.new("L", (radius * 2, radius * 2), 0)
    draw_corner = Image.new("L", (radius * 2, radius * 2), 0)
    # 簡易丸角: 楕円で丸くする
    from PIL import ImageDraw
    d = ImageDraw.Draw(corner)
    d.ellipse((0, 0, radius * 2, radius * 2), fill=255)
    # 4隅に貼る
    mask.paste(corner.crop((0, 0, radius, radius)), (0, 0))
    mask.paste(corner.crop((radius, 0, radius * 2, radius)), (w - radius, 0))
    mask.paste(corner.crop((0, radius, radius, radius * 2)), (0, h - radius))
    mask.paste(corner.crop((radius, radius, radius * 2, radius * 2)), (w - radius, h - radius))
    # マスクの中心は塗りつぶし
    fill = Image.new("L", (w - 2 * radius, h - 2 * radius), 255)
    mask.paste(fill, (radius, radius))
    # マスク適用
    logo_img.putalpha(mask)
    # 合成位置
    x = (base_img.width - w) // 2
    y = (base_img.height - h) // 2
    out = base_img.copy()
    out.alpha_composite(logo_img, (x, y))
    return out

def to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def generate_qr_svg_bytes(data: str, ec, border: int) -> bytes:
    # SVG はリサイズを持たない（ベクタ）。色指定は簡易（モノクロ想定）
    factory = qrcode_svg.SvgImage
    qr = qrcode.QRCode(
        version=None, error_correction=ec, box_size=10, border=border, image_factory=factory
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image()
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()

# --- UI 動作 ---
normalized_url = _normalize_url(url, add_https)

col_prev, = st.columns(1)
with col_prev:
    st.subheader("プレビュー")
    if not normalized_url:
        st.info("URL を入力してください。")
    elif not validators.url(normalized_url):
        st.error("URL が不正です。例: https://example.com")
    else:
        ec = _ec_from_label(ec_level)
        qr_img = generate_qr_pil(
            normalized_url, ec, box_size, border, dark_color, light_color, size_px
        )
        if logo_file is not None:
            try:
                logo = Image.open(logo_file)
                qr_img = overlay_logo(qr_img, logo, logo_scale)
            except Exception as e:
                st.warning(f"ロゴ合成に失敗しました: {e}")

        st.image(qr_img, caption=normalized_url, use_column_width=False)

        png_bytes = to_png_bytes(qr_img)
        svg_bytes = generate_qr_svg_bytes(normalized_url, ec, border)

        col_dl1, col_dl2 = st.columns(2)
        with col_dl1:
            st.download_button(
                "⬇️ PNG をダウンロード",
                data=png_bytes,
                file_name="qrcode.png",
                mime="image/png",
            )
        with col_dl2:
            st.download_button(
                "⬇️ SVG をダウンロード（ベクター）",
                data=svg_bytes,
                file_name="qrcode.svg",
                mime="image/svg+xml",
            )

st.markdown("---")
st.caption("ヒント: ロゴを載せる場合は誤り訂正レベルを Q または H に上げると読み取りやすくなります。")
