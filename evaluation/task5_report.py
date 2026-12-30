"""Render the local, self-contained Task 5 benchmark from verified outputs."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import pandas as pd

LABELS = {
    "last_10s":"Giữ 10 giây cuối", "mean_60s":"Giữ phút trước", "ewma_60s":"EWMA 60 giây",
    "moving_average":"Moving Average", "arima":"ARIMA", "lightgbm":"LightGBM",
    "gru":"GRU", "gru_lightgbm":"GRU + LightGBM", "equal4":"Bốn mô hình · đều",
    "ensemble":"Bốn mô hình · có trọng số",
}


def policy(scores):
    rows = []
    for key, group in scores.groupby(["protocol","minutes","target"], sort=False):
        val = group[group.split=="val"].set_index("method")
        test = group[group.split=="test"].set_index("method")
        if set(val.index)!=set(LABELS) or set(test.index)!=set(LABELS) or len(group)!=2*len(LABELS):
            raise ValueError("Incomplete scores")
        method = min(LABELS, key=lambda name:(val.at[name,"MAE"], val.at[name,"RMSE"]))
        result = test.loc[method]
        rows.append(dict(protocol=key[0],minutes=key[1],target=key[2],selected=method,
                         val_mae=float(val.at[method,"MAE"]), test_mae=float(result.MAE),
                         test_rmse=float(result.RMSE),samples=int(result.samples),
                         gain_vs_gru_pct=float(result.gain_vs_gru_pct),
                         gain_vs_mean_60s_pct=float(result.gain_vs_mean_60s_pct)))
    return rows


def publish(root):
    source = root/"results"
    scores = pd.read_csv(source/"scores.csv")
    choices = policy(scores)
    with (root/"selected.csv").open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(choices[0]))
        writer.writeheader()
        writer.writerows(choices)
    config = json.loads((source/"report.json").read_bytes())
    predictions = pd.read_csv(source/"predictions.csv")
    test = predictions[predictions.split=="test"]
    payload = dict(scores=scores.to_dict("records"),choices=choices,methods=LABELS,
                   models=config["configurations"],rows=test.round(7).to_dict("records"))
    blob = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",",":")).replace("<", r"\u003c")
    with (root/"index.html").open("x", encoding="utf8") as f:
        f.write(PAGE.replace("/*PAYLOAD*/", blob))


PAGE = r"""<!doctype html>
<html lang="vi"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Đánh giá dự báo đám đông · SE363</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:#142d3b;font:15px/1.5 'Segoe UI',sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1120px;margin:auto;padding:32px 30px 48px}h1,h2,p{margin:0}h1{font-size:clamp(28px,4vw,40px);line-height:1.25;letter-spacing:-1px;margin:8px 0}
h2{font-size:20px;letter-spacing:-.4px;margin-bottom:5px}.muted,small{color:#476071}.muted{font-size:14px}
header{font-size:12px;font-weight:700;color:#087064;letter-spacing:1.5px}.row,.grid,.controls{display:grid;gap:14px}
.controls{grid-template-columns:2fr 1.6fr 1fr;margin:22px 0 16px}label{font-size:13px;font-weight:600;display:block}
select{display:block;width:100%;font:inherit;font-weight:500;background:white;color:inherit;margin-top:4px;border:1px solid #bed0da;border-radius:8px;padding:9px}
.row{grid-template-columns:repeat(3,1fr)}.grid{grid-template-columns:1.85fr 1fr;margin-top:14px;align-items:start}
section,article{border:1px solid #dce5eb;border-radius:14px;background:white;padding:20px;min-width:0}
article strong{display:block;font-size:31px;line-height:1.4;letter-spacing:-.5px}article:first-child{background:#143a49;color:white;border-color:#143a49}article:first-child small{color:#d3eef1}
section+section,section.below{margin-top:14px}.scroll{overflow-x:auto}table{width:100%;font-size:14px;border-collapse:collapse;margin-top:13px}td,th{padding:9px 8px;text-align:right;border-bottom:1px solid #edf1f5;white-space:nowrap}
th{font-size:12px;color:#466371;background:#f0f5f7}td:first-child,th:first-child{text-align:left}tr.win{background:#e2f6ef;color:#005b4a;font-weight:700}
td.rank{width:34%;padding-right:12px}td.rank span{display:block;height:7px;border-radius:4px;background:#84a5b5}tr.win td.rank span{background:#07846e}
.positive{color:#04725d}.negative{color:#ad451f}.stack{height:15px;border-radius:5px;overflow:hidden;display:flex;margin:16px 0}
.line,.legend{display:flex;gap:12px;align-items:center}.line{justify-content:space-between;margin:6px 0}.legend{flex-wrap:wrap;margin:12px 0;font-size:13px}.dot{display:inline-block;height:10px;width:10px;border-radius:3px;margin-right:6px}
.caption{font-size:13px;color:#426071;margin-top:14px}.charthead{display:flex;flex-wrap:wrap;gap:12px;align-items:end;justify-content:space-between}.charthead select{min-width:110px}
svg{display:block;width:100%;height:auto;min-width:550px}svg text{font-size:13px;fill:#486170}
a{color:#026b60}footer{margin-top:18px}li{margin:7px 0}ul{padding-left:20px;margin-bottom:0}
@media(max-width:780px){main{padding:18px 14px}.controls,.grid,.row{grid-template-columns:1fr}.row{gap:8px}article,section{padding:16px}article strong{font-size:27px}}
@media print{main{padding:0}.grid,.row,section{break-inside:avoid}article:first-child,article:first-child small{color:#142d3b}body{background:white}}
</style></head>
<body><main>
<header>SE363 &nbsp; / &nbsp; NHÓM 19 &nbsp; / &nbsp; TASK 5</header>
<h1>Dự báo đám đông tại 7 camera</h1>
<p class="muted">Từ 60 giây gần nhất, dự báo số người trung bình trong vùng hoặc tổng lượt qua vạch vàng theo hai chiều.</p>
<div class="controls">
<label>Bộ dữ liệu<select id="source"><option value="v7">V7 · GD5.1</option><option value="legacy">Bộ gốc · GRU đã lưu</option></select></label>
<label>Đại lượng<select id="task"><option value="mean_occupancy">Số người trong vùng</option><option value="flow_crossings">Lưu lượng qua vạch</option></select></label>
<label>Dự báo trước<select id="h"><option value="1">1 phút</option><option value="3">3 phút</option><option value="5">5 phút</option></select></label>
</div>
<div class="row">
<article><small>MAE kiểm tra · mô hình đã chọn</small><strong id="score"></strong><small id="picked"></small></article>
<article><small>Thay đổi MAE so với GRU</small><strong id="delta"></strong><small id="ref"></small></article>
<article><small>Thay đổi MAE so với giữ phút trước</small><strong id="gain"></strong><small id="baseline"></small></article>
</div>
<div class="grid">
<section><h2>So sánh trên tập kiểm tra</h2><p id="count" class="muted"></p>
<div class="scroll"><table><thead><tr><th>Phương pháp</th><th></th><th>MAE</th><th>RMSE</th></tr></thead><tbody id="table"></tbody></table></div>
<p class="caption">Sai số càng thấp càng tốt. Màu xanh đánh dấu lựa chọn theo MAE thấp nhất trên tập xác thực. Khi bằng nhau, xét RMSE. Các thanh thể hiện MAE kiểm tra.</p>
<p class="caption" id="tie"></p></section>
<div>
<section><h2>Tổ hợp bốn mô hình</h2><p id="blend" class="muted"></p><div class="stack" id="stack"></div><div id="legend"></div>
<p id="detail" class="caption"></p><p class="caption">Duyệt 84 bộ trọng số trên tập xác thực. Mỗi mô hình đóng góp ít nhất 10%. Tổ hợp GRU + LightGBM chia đều 50/50.</p></section>
<section><h2>Đọc kết quả</h2><p id="insight"></p><p class="caption" id="split"></p></section>
</div></div>
<section class="below"><div class="charthead">
<div><h2>Dự báo tại từng thời điểm</h2><p class="muted" id="chartNote"></p></div>
<label>Camera<select id="cam"></select></label>
<label>Đường so sánh<select id="model"></select></label></div>
<div class="legend" id="plotLegend"></div>
<div class="scroll"><svg viewBox="0 0 940 257" role="img" aria-label="Giá trị đích và dự báo tại mỗi mốc" id="plot"></svg></div>
<p class="caption">Mỗi điểm là một dự báo cho cả khoảng thời gian sắp tới. Trục ngang ghi thời điểm bắt đầu dự báo trong video. Các mốc cách nhau 10 giây nên có phần tương lai trùng nhau.</p></section>
<section class="below"><h2>Phạm vi kiểm chứng</h2><ul>
<li>Train, xác thực và kiểm tra được tách theo thứ tự thời gian. Cả lịch sử và đích của từng mẫu nằm trong một tập, cùng một camera và không đi qua khoảng thiếu hình.</li>
<li>V7 dùng sự kiện đã xác nhận ở đầu vào, thời điểm cắt vạch ở đích. Bộ gốc giữ quy trình lịch sử để đối chiếu GRU đã lưu. Không so sánh trực tiếp MAE giữa hai bộ.</li>
<li>Giá trị đích là kết quả bộ đếm tự động của một phiên quay. Chưa có chuỗi đếm tay độc lập để kiểm chứng sai số so với thực tế. Ở mốc 5 phút chỉ có 6 thời điểm kiểm tra mỗi camera.</li>
</ul></section>
<footer class="legend"><a href="selected.csv">Lựa chọn theo xác thực</a><a href="results/scores.csv">MAE và RMSE</a><a href="results/by_camera.csv">Theo camera</a><a href="results/predictions.csv">Từng dự báo</a><a href="verification.json">Kiểm chứng</a></footer>
</main><script>
const D=/*PAYLOAD*/;
const el=id=>document.getElementById(id), name=k=>D.methods[k];
const fmt=(v,d=3)=>Number(v).toFixed(d).replace(".",",");
const fill=(id,txt)=>{el(id).textContent=txt};
const pct=v=>(v>=0?"Giảm ":"Tăng ")+fmt(Math.abs(v),2)+"%";
const dot=(c,s)=>'<span><i class="dot" style="background:'+c+'"></i>'+s+'</span>';
const palette=["#6d91ae","#e6a546","#08766c","#6851a3"];
function selection(){
 const p=el("source").value, h=+el("h").value, t=el("task").value;
 const group=r=>r.protocol===p&&r.minutes===h&&r.target===t;
 const choice=D.choices.find(group),scores=D.scores.filter(r=>group(r)&&r.split==="test").sort((a,b)=>a.MAE-b.MAE);
 const get=m=>scores.find(r=>r.method===m), cfg=D.models.find(r=>r.protocol===p&&r.minutes===h), c=cfg.targets[t];
 const unit=t==="mean_occupancy"?"người/vùng":"lượt/vạch";
 return {p,h,t,group,choice,scores,get,cfg,c,unit};
}
function update(){
 const legacy=el("source").value==="legacy";
 if(legacy) el("h").value="1";
 el("h").disabled=legacy;
 const {p,h,t,choice,scores,get,cfg,c,unit}=selection();
 fill("score",fmt(choice.test_mae));fill("picked",name(choice.selected)+" · "+unit);
 for(const [id,v] of [["delta",choice.gain_vs_gru_pct],["gain",choice.gain_vs_mean_60s_pct]]){
   fill(id,pct(v));el(id).className=v>=0?"positive":"negative";
 }
 fill("ref","GRU đạt MAE "+fmt(get("gru").MAE));fill("baseline","Giữ phút trước đạt MAE "+fmt(get("mean_60s").MAE));
 fill("count",scores[0].origins+" mốc × 7 camera = "+choice.samples+" mẫu · "+unit);
 el("table").innerHTML=scores.filter(r=>r.method!=="mean_60s"||c.moving_average!=="mean_60s").map(r=>
    '<tr class="'+(r.method===choice.selected?"win":"")+'"><td>'+name(r.method)+'</td><td class="rank"><span style="width:'+100*r.MAE/scores.at(-1).MAE+'%"></span></td><td>'+fmt(r.MAE)+'</td><td>'+fmt(r.RMSE)+'</td></tr>').join("");
 fill("tie",c.moving_average==="mean_60s"?"Moving Average chọn 60 giây ở cấu hình này, trùng với cách giữ phút trước sau khi quy đổi theo khoảng dự báo. Bảng gộp hai dòng giống nhau.":"");
 fill("blend","MAE kiểm tra "+fmt(get("ensemble").MAE)+" · "+pct(get("ensemble").gain_vs_gru_pct).toLowerCase()+" so với GRU.");
 const w=Object.entries(c.weights);
 el("stack").innerHTML=w.map(([k,v],i)=>'<span style="width:'+v*100+'%;background:'+palette[i]+'"></span>').join("");
 el("legend").innerHTML=w.map(([k,v],i)=>'<div class="line">'+dot(palette[i],name(k))+'<b>'+Math.round(v*100)+'%</b></div>').join("");
 fill("detail","ARIMA("+c.arima.split("").join(", ")+"). LightGBM dùng "+c.lightgbm.match(/\d+/g).join(" lá và ")+" vòng. GRU chọn epoch "+cfg.gru_epoch+".");
 fill("insight",scores[0].method===choice.selected?name(choice.selected)+" đứng đầu cả tập xác thực và tập kiểm tra.":name(choice.selected)+" đứng đầu tập xác thực. Trên tập kiểm tra, "+name(scores[0].method)+" có MAE thấp nhất ("+fmt(scores[0].MAE)+").");
 fill("split",[cfg.samples.train,cfg.samples.val,cfg.samples.test].join(" / ")+" mẫu huấn luyện, xác thực và kiểm tra. "+(legacy?"Dùng nguyên trọng số GRU gốc.":"GRU huấn luyện riêng cho mốc "+h+" phút."));
 el("model").value=choice.selected;
 chart();
}
function chart(){
 const {p,h,group,unit}=selection(),cam=el("cam").value,m=el("model").value;
 const points=D.rows.filter(r=>group(r)&&r.camera_id===cam).sort((a,b)=>a.target_start_tick-b.target_start_tick);
 const lines=[["actual","#193748",p==="v7"?"Đích V7":"Đích bộ gốc"],["gru","#c17716","GRU"]];
 if(m!=="gru")lines.push([m,"#00846e",name(m)]);
 el("plotLegend").innerHTML=lines.map(([k,color,label])=>dot(color,label)).join("");
 const err=points.reduce((s,r)=>s+Math.abs(r[m]-r.actual),0)/points.length;
 fill("chartNote",cam+" · "+name(m)+" · MAE "+fmt(err)+" "+unit+" · "+points.length+" mốc");
 const max=Math.max(.1,...points.flatMap(r=>lines.map(([k])=>r[k])))*1.08;
 const px=i=>64+845*i/(points.length-1), py=v=>217-198*v/max;
 let svg="";
 for(let i=0;i<=4;i++){
    const v=max*i/4;
    svg+='<path d="M64 '+py(v)+'h845" stroke="#dce7ec"/><text x="54" text-anchor="end" y="'+(py(v)+4)+'">'+fmt(v,max<1?2:1)+'</text>';
 }
 const time=t=>String(Math.floor(t/600)).padStart(2,"0")+":"+String(t/10%60).padStart(2,"0");
 const marks=new Set(Array.from({length:6},(_,j)=>Math.round((points.length-1)*j/5)));
 for(const i of marks)svg+='<text x="'+px(i)+'" y="241" text-anchor="middle">'+time(points[i].target_start_tick)+'</text>';
 for(const [k,col,label] of lines){
   svg+='<polyline fill="none" stroke="'+col+'" stroke-width="2.7" stroke-linejoin="round" points="'+points.map((r,i)=>px(i)+","+py(r[k])).join(" ")+'"/>';
   points.forEach((r,i)=>{svg+='<circle cx="'+px(i)+'" cy="'+py(r[k])+'" r="3" fill="'+col+'"><title>'+label+" · "+time(r.target_start_tick)+" · "+fmt(r[k])+"</title></circle>"});
 }
 el("plot").innerHTML=svg;
}
el("cam").innerHTML=Array.from({length:7},(_,i)=>"<option>CAM0"+(i+1)+"</option>").join("");
el("model").innerHTML=Object.entries(D.methods).map(([k,v])=>'<option value="'+k+'">'+v+"</option>").join("");
for(const id of ["source","task","h"])el(id).onchange=update;
for(const id of ["cam","model"])el(id).onchange=chart;
update();
</script></body></html>"""


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    publish(parser.parse_args().out)
