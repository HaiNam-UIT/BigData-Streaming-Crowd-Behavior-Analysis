"""Streamlit entry point for the seven-camera V7 replay."""
import json
from pathlib import Path
import sys

import streamlit as st

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
from dashboard.session import build
from dashboard.frames import PREVIEWS

st.set_page_config(page_title="Plaza · Giám sát quảng trường", layout="wide", initial_sidebar_state="collapsed")
st.html("""<style>
[data-testid=stHeader], [data-testid=stToolbar] {display:none}
.stApp {background:#f4f6fa}
.stMainBlockContainer {max-width:1550px;padding:0 1rem 1rem}
@media(max-width:700px){.stMainBlockContainer{padding:0 5px}}
</style>""")


@st.cache_data(show_spinner="Đang đọc phiên Plaza 01…")
def load_session_json():
    return json.dumps(build(), allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def page(payload):
    source = (HERE / "plaza.html").read_text(encoding="utf8")
    return (source.replace("/*STYLE*/", (HERE / "plaza.css").read_text(encoding="utf8"))
            .replace("/*APP*/", (HERE / "plaza.js").read_text(encoding="utf8"))
            .replace("/*SESSION*/", payload))


try:
    payload = load_session_json()
except (OSError, ValueError, KeyError, AssertionError) as exc:
    st.error("Chưa thể mở phiên V7. Kiểm tra các tệp đầu vào theo docs/gd6-1.md.")
    st.code(str(exc))
    if st.button("Đọc lại dữ liệu"):
        st.rerun()
    st.stop()

if not st.get_option("server.enableStaticServing") or not PREVIEWS.exists():
    st.warning("Ảnh camera chưa sẵn sàng. Tạo ảnh và bật phục vụ tệp tĩnh theo docs/gd6-1.md.")

st.iframe(page(payload), height="content", alt="Giám sát Plaza 01 trên 7 camera")
