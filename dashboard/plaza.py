"""Streamlit entry point for the official H demo and archived GD6.1 replay."""
from pathlib import Path
import sys

import streamlit as st

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))
from dashboard.session import build
from dashboard.frames import PREVIEWS
from dashboard import official

archive = st.query_params.get("replay") == "gd61"
st.set_page_config(page_title="Plaza · " + ("GD6.1" if archive else "Demo H"), layout="wide", initial_sidebar_state="collapsed")
st.html("""<style>
[data-testid=stHeader], [data-testid=stToolbar] {display:none}
.stApp {background:#f4f6fa}
.stMainBlockContainer {max-width:1550px;padding:0 1rem 1rem}
@media(max-width:700px){.stMainBlockContainer{padding:0 5px}}
</style>""")


@st.cache_data(show_spinner="Đang đọc phiên Plaza 01…")
def load_replay(archived):
    if archived:
        return official.render(build(), None)
    data = official.build()
    official.prepare_photos()
    return official.render(data, "/app/static/plaza/" + official.SESSION)


try:
    page = load_replay(archive)
except (OSError, ValueError, KeyError, AssertionError) as exc:
    st.error("Kiểm tra các tệp GD6.1 trong docs/gd6-1.md." if archive else
             "Chưa mở được phiên H. Kiểm tra dữ liệu theo docs/plaza-h.md hoặc mở bản HTML đã giải nén.")
    st.code(str(exc))
    if st.button("Đọc lại dữ liệu"):
        st.rerun()
    st.stop()

if not st.get_option("server.enableStaticServing") or not PREVIEWS.exists():
    st.warning("Ảnh camera chưa sẵn sàng. Tạo ảnh và bật phục vụ tệp tĩnh theo docs/gd6-1.md.")

st.iframe(page, height="content", alt="Giám sát Plaza 01 trên 7 camera")
