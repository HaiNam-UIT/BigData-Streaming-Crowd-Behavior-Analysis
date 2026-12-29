"""Combine audited GD6.2 sessions, including the old HTTP reference, without editing them."""
from __future__ import annotations

import argparse
from bisect import bisect_right
import csv
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from statistics import mean

from evaluation.report_gd3 import distribution, load


def compare(r, runs, reference):
    folder = runs / r["session"]
    info = load(folder / "trial.json")
    worker = folder / "worker"
    summary = load(worker / "summary.json")
    trace = load(worker / "timing.json")
    ticks, receipts = trace["ticks"], trace["receipts"]
    first = min(x[4] for x in receipts)
    last = max(x[4] for x in receipts)
    done = [t["done_ms"] for t in ticks]
    if (r["ticks"] != len(ticks) or len(receipts) != r["images"] or r["missing"]
            or r["model"]["model"] != "plaza-yolo26n-v7.pt"
            or [t["tick"] for t in ticks] != list(range(info["start"], info["start"]+info["ticks"]))):
        raise ValueError("Incomplete or incompatible run")
    sent = {}
    for tick, cam, partition, offset, created, poll in receipts:
        sent[tick] = max(created, sent.get(tick, created))
    wait = [t["done_ms"] - sent[t["tick"]] for t in ticks]
    windows = r["live"]["windows"]
    if len(windows) != (len(ticks) - 20) // 100:
        raise ValueError("Incomplete browser coverage")
    diffs, flows = [], []
    if (r["start_tick"], r["ticks"]) == (1200, 820):
        ref = next(reference.glob("gd3bench-full-{}-*".format(r["count"]))) / "worker/live"
        for w in windows:
            name = str(w["end"] - 100) + ".json"
            a, b = load(ref / name)["rows"], load(worker / "live" / name)["rows"]
            for cam in a:
                diffs.append(abs(a[cam]["occupancy"] - b[cam]["occupancy"]))
                flows.append(abs(a[cam]["flow"] - b[cam]["flow"]))
    span = (done[-1] - first) / 1000
    return dict(session=r["session"], count=r["count"], size=r["model"]["imgsz"],
                target_fps=r["target_fps"], frames=r["images"], ticks=r["ticks"],
                first_tick=r["start_tick"], trigger_s=info.get("trigger_seconds", 5),
                overlap=summary.get("overlap", False), seek_s=round(summary.get("seek_before_ready_ms", 0)/1000, 3),
                worker_fps=round(r["images"]/span, 2), storage_fps=r["pipeline_fps"],
                dashboard_fps=r["live"]["display_fps"], dashboard_windows=len(windows),
                dashboard_p50_s=round(r["live"]["e2e_ms"]["p50"]/1000, 3),
                dashboard_p95_s=round(r["live"]["e2e_ms"]["p95"]/1000, 5),
                tail_s=r["tail_ms"]/1000, kafka_pending=r["backlog"]["at_last_publish"],
                unfinished=(len(ticks)-bisect_right(done, last))*r["count"],
                kafka_peak=r["backlog"]["peak_records"],
                first10_p50_ms=distribution(wait[:100])["p50"], last10_p50_ms=distribution(wait[-100:])["p50"],
                lag_p95_ms=r["worker_latency_ms"]["p95"],
                step_median_ms=distribution([b-a for a,b in zip(done,done[1:])])["p50"],
                cpu=r["cpu_mean"], gpu=r["gpu_mean"], vram_mib=r["vram_max_mib"],
                gpu_samples=r["gpu_samples"], missing_gpu_samples=r.get("unavailable_gpu_samples",0),
                available_ram_mib=r["available_ram_min_mib"], crossings=r["events"]["zone-crossings"],
                occupancy_difference=round(mean(diffs),4) if diffs else None,
                flow_difference=round(mean(flows),4) if flows else None,
                spark_p95_ms=r["spark_ms"]["p95"], track_hash=r["tracking_sha256"])


def snapshot(root):
    previous = Path("artifacts/runs/plaza_dual_gd1_20261223_1358")
    names = set(load(previous / "before.json"))
    for directory in (previous, Path("artifacts/runs/gd62/r1")):
        names.update(p.as_posix() for p in directory.rglob("*") if p.is_file())
    names.update(["docs/gd6-2.json", "docs/gd6-2.md", "artifacts/runs/gd62/current.json",
                  "producer/video_sources.yaml"])
    root.mkdir(exist_ok=False)
    original = {s:sha256(Path(s).read_bytes()).hexdigest() for s in sorted(names)}
    with (root / "before.json").open("x", encoding="utf8") as f:
        json.dump(original, f, indent=1)
    print(len(original), "protected files")


def check_files(root):
    old = load(root / "before.json")
    new = {s: sha256(Path(s).read_bytes()).hexdigest() for s in old}
    with (root / "after.json").open("x", encoding="utf8") as f:
        json.dump(new, f, indent=1)
    if old != new:
        raise ValueError("A protected file changed")
    return len(old)


def combine(root, names):
    reference = Path("artifacts/runs/gd62/r1")
    rows, paints = [], []
    for name, folder in [("GD6.2", reference)] + [(s, root/s/"r1") for s in names]:
        for r in load(folder/"report.json"):
            rows.append(dict(scenario=name, **compare(r, folder, reference)))
            for w in r["live"]["windows"]:
                paints.append(dict(scenario=name, count=r["count"], **w))
    if not any(r["count"]==7 and r["size"]==640 for r in rows):
        raise ValueError("At least one 7-camera 640 run is required")
    if not (root/"gd1/protocol.json").is_file():
        raise ValueError("Missing paired GD1 verification")
    if any((r["first_tick"],r["ticks"])!=(1200,820) for r in rows):
        raise ValueError("Comparison requires the original GD6.2 time range")
    n = check_files(root)
    for filename, data in [("summary", rows), ("windows", paints)]:
        with (root/f"{filename}.csv").open("x", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    return rows, paints, n

def fmt(x, digits=2):
    return "–" if x is None else f"{x:.{digits}f}".replace(".", ",")


def title(r):
    if r['scenario'] == "GD6.2":
        return "GD6.2 · HTTP 960"
    mode = "Song song" if r["overlap"] else "Tuần tự"
    return f"{mode} · {r['size']} · {r['trigger_s']} s"


def html_report(root, rows, paints, n):
    import html
    def table(head, body):
        thead = "".join(f"<th>{escape(k)}</th>" for k in head)
        tbody = "".join("<tr>"+"".join(f"<td>{escape(str(v))}</td>" for v in vals)+"</tr>" for vals in body)
        return f'<div class="scroll"><table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table></div>'

    old = next(r for r in rows if r["count"] == 7 and r["scenario"] == "GD6.2")
    seven = [r for r in rows if r["count"] == 7 and r["first_tick"] == 1200 and r["ticks"] == 820]
    final = min((r for r in seven if r["size"]==640), key=lambda r: (r["tail_s"] >= 1, r["dashboard_p95_s"]))
    with (root/"gd1/accuracy.csv").open(encoding="utf8") as f:
        accuracy = [a for a in csv.DictReader(f) if a["camera"]=="ALL" and a["split"] in ("all","test")]
    if len(accuracy)!=4:
        raise ValueError("Expected two paired GD1 accuracy reports")
    accuracy_table = table(["Đầu vào","Tập","Ảnh","MAE","Clip","Đúng","Thừa","Thiếu","F1"],
        [[a["imgsz"],"Kiểm tra" if a["split"]=="test" else "Toàn bộ", a["images"],fmt(float(a["mae"]),3),
          a["clips"],a["tp"],a["fp"],a["fn"],fmt(100*float(a["f1"]))+"%"] for a in accuracy])
    ready = [r for r in rows if r["scenario"]!="GD6.2" and r["tail_s"] < 1 and r["kafka_pending"] <= r["target_fps"]
             and r["worker_fps"] >= .99*r["target_fps"] and r["dashboard_p95_s"] <= 10]
    limit = max((r["count"] for r in ready), default=0)
    accepted = " · ".join(f'{r["count"]} camera ({title(r)})' for r in ready)
    capacity = f"Mức cao nhất đạt tiêu chí trong các lượt đã đo là {limit} camera. Các lượt đạt gồm {accepted}."
    if 0 < limit < 7:
        capacity += " Chưa đo riêng 4, 5 và 6 camera, nên chưa thể kết luận giới hạn nằm ở đâu giữa 3 và 7."

    cards = [("Nguồn phát", "7 × 10", "khung/giây"),
             ("Worker", fmt(final['worker_fps']), "khung/giây"),
             ("Trễ P95", fmt(final['dashboard_p95_s']) + " s", "đến trình duyệt"),
             ("Xử lý nốt", fmt(final['tail_s'],3) + " s", "sau bản ghi cuối")]
    summary = "".join(f"<div><small>{k}</small><strong>{v}</strong><small>{d}</small></div>" for k,v,d in cards)
    view = sorted(rows,key=lambda r:r["count"])
    missing = " ".join(
        f'{title(r)} với {r["count"]} camera thiếu {r["missing_gpu_samples"]} mẫu GPU, còn {r["gpu_samples"]} mẫu hợp lệ.'
        for r in rows if r["missing_gpu_samples"])
    variants = [r for r in seven if r["size"]==640]
    same = len(variants)>1 and len({r["track_hash"] for r in variants})==1
    consistency = "Các lượt 640 cũng có kết quả tracking trùng nhau." if same else ""
    scope = "Dữ liệu dùng cùng trọng số V7 và PyTorch " + escape(load(root/"gd1/protocol.json")["torch"]) + "."
    fps = table(["Cấu hình","Cam","Mục tiêu","Worker¹","Lưu trữ","Web²","P50 (s)","P95 (s)"],
          [[title(r), r["count"],r["target_fps"],fmt(r["worker_fps"]),fmt(r["storage_fps"]),
            fmt(r["dashboard_fps"]),fmt(r["dashboard_p50_s"]),fmt(r["dashboard_p95_s"])] for r in view])
    pressure = table(["Cấu hình","Cam","Kafka cuối","Chưa xong","Xử lý nốt (s)","CPU","GPU","RAM trống³","VRAM³"],
              [[title(r),r["count"],r["kafka_pending"],r["unfinished"],fmt(r["tail_s"],3),
                fmt(r["cpu"],1)+"%",fmt(r["gpu"],1)+"%",r["available_ram_mib"],r["vram_mib"]] for r in view])
    drift = table(["Cấu hình","Lượt qua vạch","Chênh số người TB","Chênh lưu lượng TB","Định vị trước (s)"],
                  [[title(r),r["crossings"],fmt(r["occupancy_difference"],3),fmt(r["flow_difference"],3),
                    fmt(r["seek_s"],2)] for r in seven])
    if not limit:
        capacity = "Chưa có lượt nào đạt đủ tiêu chí."
    lines = []
    palette = ["#6b7280", "#ae580c", "#04776b", "#3457ad", "#9b4096"]
    bound = max(p["e2e_ms"] for p in paints)/1000
    for i,r in enumerate(seven):
        times = [p["e2e_ms"]/1000 for p in paints if p["scenario"]==r["scenario"] and p["count"]==7]
        bars = "".join(f'<td><span>{fmt(t,1)}</span><i style="background:{palette[i%5]};width:{max(1,100*t/bound):.2f}%"></i></td>' for t in times)
        lines.append(f"<tr><td>{title(r)}</td>{bars}</tr>")
    headers = "".join(f"<th>+{j*10} s</th>" for j in range(1,9))
    graph = f'<div class="scroll"><table class="graph"><thead><tr><th>Cấu hình</th>{headers}</tr></thead><tbody>{"".join(lines)}</tbody></table></div>'
    links = "".join(f'<li><a href="{html.escape(s,quote=True)}/r1/report.json">Biên bản {escape(s)}</a></li>'
                    for s in dict.fromkeys(r["scenario"] for r in rows if r["scenario"]!="GD6.2"))
    pair = next((r for r in seven if not r["overlap"] and r["scenario"]!="GD6.2" and r["size"]==960),None)
    concurrent = next((r for r in seven if r["overlap"] and r["size"]==960),None)
    verified = ("Ở kích thước 960, hai lượt GPU trực tiếp và song song cho cùng kết quả tracking trên toàn bộ 5.740 khung sau khi bỏ mã phiên."
                if pair and concurrent and pair["track_hash"]==concurrent["track_hash"] else
                "Xem cột track_hash trong CSV để đối chiếu kết quả tracking theo từng phiên.")
    delta = 100 * (1-final["dashboard_p95_s"]/old["dashboard_p95_s"])
    text = f"""<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Đo hiệu năng 7 camera · SE363</title>
<style>
*{{box-sizing:border-box}}body{{margin:0 auto;max-width:1120px;padding:30px 4%;font:16px/1.55 'Segoe UI',sans-serif;color:#152c3c;background:#f6f8fa}}
h1,h2{{line-height:1.2;letter-spacing:-.02em}}h1{{font-size:clamp(30px,4vw,44px);margin:12px 0}}h2{{margin:32px 0 14px;font-size:23px}}
header{{font-size:13px;letter-spacing:.13em;font-weight:700;color:#06695f}}section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:12px}}
section div{{padding:18px;background:#133749;color:#f6ffff;border-radius:12px}}strong{{font-size:31px;display:block}}small{{color:#cce9ef}}
table{{border-collapse:collapse;width:100%;font-size:14px;background:white}}.scroll{{overflow-x:auto;border-radius:10px;border:1px solid #dbe3ea}}
th,td{{padding:10px;text-align:right;border-bottom:1px solid #ebeff4;white-space:nowrap}}th{{background:#e1ecef}}td:first-child,th:first-child{{text-align:left}}
tr:last-child td{{font-weight:600;background:#e8f6f3}}i{{height:5px;display:block;border-radius:3px;margin-top:5px}}.graph td{{min-width:75px}}
.note,li{{font-size:14px;color:#415766}}a{{color:#006c61}}ul{{padding-left:19px}}@media print{{body{{padding:0}}section div{{color:#123;background:#edf1f6}}small{{color:#345}}.scroll{{break-inside:avoid}}th,td{{padding:5px;font-size:11px}}}}
</style>
<header>SE363 &nbsp; / &nbsp; NHÓM 19 &nbsp; / &nbsp; TASK 4</header>
<h1>Độ trễ từ 7 camera đến dashboard</h1>
<p>{title(final)} giảm độ trễ P95 từ <b>{fmt(old['dashboard_p95_s'])} xuống {fmt(final['dashboard_p95_s'])} giây</b> ({fmt(delta,1)}%). Thẻ tóm tắt dùng lượt 640 có P95 thấp nhất trong các lượt xử lý nốt dưới một giây. Mỗi cấu hình chạy một lần, với video phát lại ở tốc độ gốc.</p>
<section>{summary}</section>
<p><b>{capacity}</b></p><p class="note">Tiêu chí tham khảo dùng trong phép đo trên đoạn 82 giây gồm tốc độ worker đạt ít nhất 99% nguồn, hàng đợi cuối tối đa một giây dữ liệu, xử lý nốt dưới 1 giây và P95 hiển thị không vượt quá một chu kỳ 10 giây.</p>
<h2>Trình duyệt nhận từng cửa sổ sau bao lâu?</h2>
{graph}
<p class="note">Đơn vị giây. Mỗi cột là một cửa sổ 10 giây. Đo từ thời điểm nguồn gửi khung cuối cửa sổ lên Kafka tới khi Chrome xác nhận hiển thị. Người xuất hiện đầu cửa sổ còn phải chờ phần thời gian còn lại của cửa sổ.</p>
<p class="note">Mỗi nhãn thử nghiệm ghi cách chạy, kích thước đầu vào YOLO và chu kỳ kích hoạt Spark. GD6.2 dùng Spark 5 giây. Luồng trực tiếp đọc trước một nhóm. Luồng song song còn cho GPU nhận nhóm kế tiếp trong lúc CPU cập nhật tracking. Ở 640, cả hai cách chạy đều định vị video trước khi báo sẵn sàng.</p><h2>Thông lượng và độ trễ</h2>{fps}
<p class="note">¹ Tốc độ tính từ bản ghi Kafka đầu tiên đến khi worker xử lý xong khung cuối, gồm thời gian chờ đọc video sau khi phát. GD6.2 trước đây tính riêng worker từ lần nhận nhóm đầu tiên. ² Web tính số khung đã tổng hợp trong các cửa sổ hoàn tất chia cho thời gian đến lần hiển thị cuối. Đây là số khung nguồn quy đổi mỗi giây. Dashboard cập nhật theo cửa sổ 10 giây.</p>
<h2>Hàng đợi và tài nguyên</h2>{pressure}
<p class="note">Kafka cuối là số bản ghi chưa được worker đọc khi nguồn dừng. Cột chưa xong tính thêm các khung đang giải mã, dự đoán hoặc theo dõi. CPU và GPU là trung bình toàn máy. ³ RAM trống thấp nhất và VRAM sử dụng cao nhất tính theo MiB trong lúc worker chạy. {missing}</p>
<h2>Kiểm tra sai khác đầu ra của 7 camera</h2>{drift}
<p>{verified} {consistency}</p>
<p class="note">Cột lượt qua vạch gồm mọi vạch trong 82 giây. Hai cột chênh là trung bình độ lệch tuyệt đối so với đầu ra GD6.2 trên 56 cặp camera và cửa sổ. Đây là phép đo thay đổi đầu ra. Cần nhãn người độc lập để kết luận về độ chính xác.</p>
<h2>Đổi kích thước đầu vào ảnh hưởng thế nào?</h2>
{accuracy_table}
<p class="note">{scope} MAE là sai số tuyệt đối trung bình của số người trong vùng, càng nhỏ càng tốt. F1 tổng hợp độ chính xác và độ bao phủ của sự kiện qua vạch, càng cao càng tốt. Hai cấu hình dùng cùng nhãn GD1, 21.300 khung gồm cả ngữ cảnh, cùng ByteTrack và ngưỡng khớp ±5 khung. Dùng lô 12 theo quy trình chấm GD1, tách riêng khỏi phép đo trực tiếp 7 camera. Tập kiểm tra gồm 115 ảnh và 7 clip trong bộ 210 ảnh và 21 clip. <a href="gd1/accuracy.csv">Xem từng camera</a>.</p>
<h2>Phạm vi phép đo</h2>
<ul><li>Video Plaza từ giây 120 đến trước giây 202, tốc độ 10 khung/giây/camera. 80 giây được tổng hợp, 2 giây cuối dùng để xác nhận sự kiện. P95 chỉ dựa trên 8 lần hiển thị mỗi lượt.</li>
<li>V7 dùng chung cho đếm trong vùng và qua vạch, mỗi camera có ByteTrack riêng. Chế độ GPU đọc ảnh BGR, chạy FP16 tại máy, chỉ nén JPEG cho ảnh xem trước. Bản song song định vị video trước khi báo sẵn sàng, xử lý tuần tự kết quả theo thời gian.</li>
<li>Kafka → worker → Kafka → Spark → PostgreSQL và Parquet → Chrome. Không tính lúc mở dịch vụ, nạp mô hình và khởi động Spark. Mốc cũ là biên bản GD6.2 đã lưu. Các lượt chạy khác thời điểm và trạng thái máy.</li>
<li>Giữ nguyên {format(n,',').replace(',', '.')} tệp đã kiểm tra bằng SHA-256, gồm nhãn, mô hình, cấu hình và kết quả cũ. Chưa kiểm tra độ bền trong cả phiên 35 phút.</li></ul>
<h2>Dữ liệu đối chiếu</h2><ul><li><a href="summary.csv">Bảng tổng hợp CSV</a> · <a href="windows.csv">Từng lần hiển thị</a></li>{links}</ul></html>"""
    with (root/"index.html").open("x", encoding="utf8") as f:
        f.write(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("scenarios", nargs="*")
    parser.add_argument("--snapshot", action="store_true")
    args = parser.parse_args()
    if args.snapshot:
        snapshot(args.root)
        raise SystemExit(0)
    if not args.scenarios:
        parser.error("Pass completed scenarios matching GD6.2")
    for s in args.scenarios:
        if not s.isidentifier() or not (args.root/s/"r1/report.json").is_file():
            parser.error("Invalid or missing scenario")
    if len(set(args.scenarios)) != len(args.scenarios):
        parser.error("Duplicate scenario")
    result = combine(args.root, args.scenarios)
    html_report(args.root, *result)
    for row in result[0]:
        print(row["scenario"], row["count"], row["worker_fps"], row["dashboard_p95_s"], row["tail_s"])
    print(result[2], "unchanged files")
