"""Run with streamlit run annotation/app.py."""
import os
import sys
from pathlib import Path

import streamlit as st
from streamlit.runtime import get_instance

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from annotation.media import DEFAULT, preview
from annotation.blind import prepare
from annotation.store import Sheet, PHOTOS, CLIPS, EVENTS, crossing

st.set_page_config(page_title="Plaza · Gán nhãn", layout="wide", page_icon="🎞️")
st.markdown("""<style>
.block-container{padding-top:2.4rem;padding-bottom:2rem;max-width:1680px}
[data-testid="stSidebar"] h2{letter-spacing:-.04em}
[data-testid="stProgress"] [role=progressbar] div div{background-color:#098477}
[data-testid="stImage"] img{border-radius:9px}
</style>""", unsafe_allow_html=True)
root = Path(os.environ.get("PLAZA_LABEL_DIR", DEFAULT))
blind = os.environ.get("PLAZA_BLIND_REVIEW") == "1"
answers = prepare(root) if blind else root
s = st.session_state
player = st.components.v2.component("plaza_player", **{
    ext: (HERE / ("player." + ext)).read_text(encoding="utf8") for ext in ("js", "css", "html")
})


def done(row):
    return row.get("ground_truth_occupancy", "") != "" or row.get("reviewed") == "yes"


def first_open(items):
    return next((i for i, r in enumerate(items) if not done(r)), 0)


def move(index):
    s[pos] = index
    s.jump = 0
    s.jump_id = s.get("jump_id", 0) + 1


def persist(sheet, message, target=None):
    try:
        sheet.save()
    except (ValueError, OSError) as exc:
        st.error(f"Chưa lưu. Đóng CSV nếu đang mở trong Excel. {exc}")
        st.stop()
    s.notice = message
    if target is not None:
        s.pending = (pos, target)
    st.rerun()


def read_data():
    try:
        return [Sheet(answers, f) for f in (PHOTOS, CLIPS, EVENTS)]
    except (ValueError, OSError) as exc:
        st.error(f"Không đọc được bộ nhãn trong {answers}. {exc}")
        st.stop()


photos, clips, events = read_data()
if "notice" in s:
    st.toast(s.pop("notice"), icon="✅")
if "pending" in s:
    k, value = s.pop("pending")
    s[k] = value
    s.jump = 0
    s.jump_id = s.get("jump_id", 0) + 1

with st.sidebar:
    st.caption("SE363   /   PLAZA 01")
    st.header("Kiểm tra độc lập" if blind else "Gán nhãn")
    if blind:
        st.caption("Ẩn nhãn ban đầu. Câu trả lời được lưu riêng trong independent_review.")
    video = st.segmented_control("Tác vụ", ["Ảnh · Đếm người", "Video · Qua vạch"],
                                 default="Ảnh · Đếm người", width="stretch",
                                 label_visibility="collapsed") == "Video · Qua vạch"
    sheet = clips if video else photos
    reviewer = st.text_input("Người gán nhãn", placeholder="Tên hoặc mã nhóm").strip()
    if blind and not reviewer:
        st.info("Nhập tên hoặc mã người kiểm tra để bắt đầu.")
        st.stop()
    cameras = sorted({r["camera_id"] for r in sheet.rows})
    cam = st.selectbox("Camera", ["Tất cả"] + cameras)
    rows = [r for r in sheet.rows if cam == "Tất cả" or r["camera_id"] == cam]
    pos = f"item_{video}_{cam}"
    if pos not in s:
        s[pos] = first_open(rows)

    def label(i):
        r = rows[i]
        return f"{'✓' if done(r) else '○'} {i+1:02}  ·  {r['camera_id']}  ·  {int(r['tick'])/10:.1f} s"

    idx = st.selectbox("Chọn mẫu", range(len(rows)), format_func=label, key=pos)
    a, b = st.columns(2)
    a.button("← Trước", disabled=idx == 0, on_click=move, args=(idx-1,), width="stretch")
    b.button("Sau →", disabled=idx == len(rows)-1, on_click=move, args=(idx+1,), width="stretch")
    remaining = [i for i in range(idx+1, len(rows)) if not done(rows[i])]
    remaining += [i for i in range(idx) if not done(rows[i])]
    nxt = remaining[0] if remaining else idx
    st.button("Mẫu chưa làm tiếp theo", disabled=not remaining, width="stretch",
              on_click=move, args=(nxt,))
    st.divider()
    st.markdown("**Tiến độ toàn bộ**")
    for text, table in [("Ảnh", photos), ("Video", clips)]:
        n = sum(map(done, table.rows))
        st.progress(n/len(table.rows), text=f"{text}  ·  {n} / {len(table.rows)}")
    st.caption(f"{len(events.rows)} lượt qua vạch đã lưu")
    with st.expander("Tải CSV"):
        for tab in (photos, clips, events):
            st.download_button(tab.path.name, tab.path.read_bytes(), tab.path.name, "text/csv",
                               on_click="ignore")
row = rows[idx]
file = row["file"]
path = (root / file).resolve()
if not path.is_relative_to(root.resolve()) or not path.is_file():
    st.error("Không có tệp trong bộ mẫu: " + file)
    st.stop()
if s.get("current") != file:
    s.current = file
    s.jump = 0
    s.jump_id = s.get("jump_id", 0) + 1
    s.edit = None

st.subheader(f"{row['camera_id']}　/　{row['zone_id']}　·　{'Qua vạch' if video else 'Đếm người'}")
st.caption(f"Mẫu {idx+1} / {len(rows)}　 ·　 {path.name}　 ·　 {'Đã hoàn thành' if done(row) else 'Chưa hoàn thành'}")
left, right = st.columns([3, 1], gap="medium")
if not video:
    left.image(str(path), width="stretch")
    left.caption("Đếm người có điểm giữa hai chân trong vùng hoặc trên viền xanh. Phóng to ảnh để kiểm tra sát biên.")
    with right:
        previous = row["ground_truth_occupancy"]
        st.markdown("**Số người trong vùng**")
        st.caption("Nhập 0 nếu vùng trống. Để trống khi chưa xác định.")
        with st.form("count_" + file + photos.version):
            count = st.number_input("Số người", min_value=0, step=1, label_visibility="collapsed",
                                    value=int(previous) if previous else None, placeholder="Chưa đếm")
            notes = st.text_area("Ghi chú", row["notes"], height=95)
            advance = st.form_submit_button("Lưu và tiếp tục", type="primary", width="stretch")
            save = st.form_submit_button("Lưu tại đây", width="stretch")
            if advance or save:
                if count is None and not notes.strip():
                    st.warning("Nhập số người hoặc ghi chú lý do chưa đếm.")
                else:
                    row.update(ground_truth_occupancy="" if count is None else str(count),
                               notes=notes.strip(), reviewer=reviewer or row["reviewer"])
                    persist(photos, "Đã lưu ảnh", nxt if advance else None)
        if row["reviewer"]:
            st.caption("Người lưu trước · " + row["reviewer"])
        st.caption("Lưu trước khi chuyển mẫu. Trong ô số, nhấn Enter để lưu và tiếp tục.")
    st.stop()

locked = done(row)
matches = [(i, e) for i, e in enumerate(events.rows) if e["file"] == file]
with left:
    with st.spinner("Chuẩn bị video…"):
        src = get_instance().media_file_mgr.add(str(preview(path)), "video/mp4", "plaza_video")
    result = player(key="player_" + file, data=dict(src=src, file=file,
                    start=int(row["frame_id"]), tick=int(row["tick"]), locked=locked,
                    frames=int(row["last_frame"])-int(row["frame_id"])+1,
                    at=s.jump, jump=str(s.jump_id), version=events.version),
                    on_mark_change=lambda: None)
    mark = result.mark
    if mark and mark["nonce"] != s.get("handled"):
        s.handled = mark["nonce"]
        if locked or mark["file"] != file:
            st.error("Clip hoặc dữ liệu đã thay đổi. Kiểm tra lại trước khi ghi.")
        else:
            events.rows.append(crossing(row, mark["frame"], mark["dir"], reviewer))
            s.jump = mark["frame"]
            s.edit = None
            persist(events, f"Đã ghi {mark['dir']} · frame {mark['frame']}")
    st.caption("Space phát/dừng　·　← → từng frame　·　Shift + ← → một giây　·　I / O / F / R ghi và dừng")
    st.caption("Ghi frame đầu tiên khi chân đổi phía giữa hai chấm. Mỗi lần bấm là một người, kể cả cùng frame.")
with right:
    st.markdown(f"**{len(matches)} lượt đã lưu**")
    st.caption(f"🔴 {row['boundary_id']} · IN / OUT　 🟡 {row['flow_id']} · FWD / REV")
    if locked:
        if st.button("Mở lại để chỉnh sửa", width="stretch"):
            row["reviewed"] = ""
            persist(clips, "Đã mở lại clip")
    else:
        if st.button("Hoàn tất clip và tiếp tục", type="primary", width="stretch"):
            row["reviewed"] = "yes"
            if blind:
                row["reviewer"] = reviewer
            persist(clips, "Đã hoàn tất clip", nxt)
        st.caption("Chỉ hoàn tất sau khi xem hết, kể cả khi có 0 lượt.")
    with st.expander("Ghi chú clip"):
        memo = st.text_area("Nhận xét", row["notes"], key="memo_"+file)
        if st.button("Lưu ghi chú"):
            row["notes"] = memo
            persist(clips, "Đã lưu ghi chú")
    if matches:
        options = [i for i, _ in reversed(matches)]
        def describe(i):
            e = events.rows[i]
            return f"#{i+1} · {e['clip_frame']} · {e['direction']}"
        selected = st.selectbox("Chọn lượt · mới nhất trước", options,
                                format_func=describe, key=file+events.version)
        event = events.rows[selected]
        if st.button("Xem lại frame", width="stretch"):
            s.jump = int(event["clip_frame"])
            s.jump_id += 1
            st.rerun()
        if not locked:
            with st.expander("Sửa hoặc xóa lượt"):
                dirs = ["IN","OUT","FORWARD","REVERSE"]
                with st.form(f"edit_{selected}_{events.version}"):
                    frame = st.number_input("Frame trong clip", 0, int(row["last_frame"])-int(row["frame_id"]),
                                            int(event["clip_frame"]))
                    direction = st.selectbox("Hướng", dirs, index=dirs.index(event["direction"]))
                    note = st.text_input("Ghi chú lượt", event["notes"])
                    if st.form_submit_button("Lưu sửa"):
                        events.rows[selected] = crossing(row, frame, direction, reviewer or event["reviewer"], note)
                        persist(events, "Đã sửa lượt")
                if st.checkbox("Xác nhận xóa", key=f"del_{selected}_{events.version}") and st.button("Xóa lượt"):
                    events.rows.pop(selected)
                    persist(events, "Đã xóa lượt")
        st.dataframe([{"Frame":e["clip_frame"],"Hướng":e["direction"],"Ghi chú":e["notes"]}
                      for _,e in reversed(matches)], height=190, hide_index=True)
