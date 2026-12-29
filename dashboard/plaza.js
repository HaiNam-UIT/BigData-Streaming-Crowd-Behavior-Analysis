"use strict";
const $ = id => document.getElementById(id);
let data = JSON.parse($("session").textContent), cams = data?.cameras, events = data?.events;
const live = !data;
const official = !live && data.counter==="H" && !!data.scores;
let idx = 19, selected = 6, page = "home", horizon = 1, timer;
let last = live ? -1 : cams[0].rows.length-1;
const paths = {
 people:"M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M17 3a4 4 0 0 1 0 8 M22 21v-2a4 4 0 0 0-3-4",
 flow:"M3 7h18l-4-4M21 17H3l4 4",
 video:"M3 5h12v14H3zM15 10l6-4v12l-6-4",
 bell:"M4 17h16l-2-3V9a6 6 0 0 0-12 0v5z M10 20q2 3 4 0",
 chart:"M2 18l7-7 5 4 8-10M15 5h7v7",
 ai:"M12 3l3 6 6 3-6 3-3 6-3-6-6-3 6-3z",
 warn:"M12 3 2 21h20zM12 9v5M12 17v.2",
 download:"M12 2v13l-5-5M12 15l5-5M4 15v6h16v-6",
 info:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v6M12 7v.4",
 play:"M6 4l13 8L6 20z",pause:"M8 5v14M16 5v14",
 prev:"M5 5v14M19 5 9 12l10 7z",next:"M19 5v14M5 5l10 7-10 7z",
 zoom:"M9 4H4v5M15 4h5v5M4 15v5h5M15 20h5v-5",arrow:"M9 6l6 6-6 6"
};
const icons = k => '<svg class="icon" viewBox="0 0 24 24" fill="'+(k==='play'?'currentColor':'none')+'" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[k]+'"/></svg>';
const color = {blue:"#2955cb",orange:"#b55812",green:"#00816a",violet:"#7743d2",red:"#c23d4b"};
const tile = (name,hue) => '<span class="tile" style="background:'+color[hue]+'12;color:'+color[hue]+'">'+icons(name)+'</span>';
const kinds = {DENSITY_SPIKE:["Tăng mật độ","chart","orange"],POSSIBLE_GATHERING:["Nghi tụ tập","people","orange"],POSSIBLE_COUNTERFLOW:["Nghi ngược dòng","flow","red"],FOREST:["Điểm AI bất thường","ai","violet"],COUNT_UNCERTAIN:["Nghi đếm thiếu","warn","red"]};
const num = (n,d=0) => n==null?"—":n.toLocaleString("vi-VN",{minimumFractionDigits:d,maximumFractionDigits:d});
const pad = n=>String(n).padStart(2,"0");
const time = tick => pad(Math.floor(tick/600))+":"+pad(Math.floor(tick%600/10))+(tick%10?","+tick%10:"");
const row = i=>cams[i].rows[idx], now=()=>row(0).last+1;
const names = x => (x||"").split("|").filter(Boolean).map(k=>kinds[k][0]).join(" · ");
const src=(i,r)=>live?"/image/"+data.session+"/"+cams[i].name+"/"+r.last:
 official?data.photoBase+"/"+cams[i].name+"-"+r.last+".jpg":"/app/static/plaza/"+cams[i].name+"/"+r.last+".jpg";
const selectedCam = () => cams[selected];
const muted = t=>'<div class="muted">'+t+'</div>';
const opt = (v,t)=>'<option value="'+v+'">'+t+'</option>';
const datum = (name,v)=>'<div>'+muted(name)+'<strong>'+v+'</strong></div>';
const sum = (rows,key)=>rows.some(r=>r[key]==null)?null:rows.reduce((a,r)=>a+r[key],0);
const state = r=> r.source_ticks===100?"Đủ khung hình":r.last+1===data.ticks?"Cuối phiên":"Thiếu "+(100-r.source_ticks)+" khung";
const tag = (t,w)=>'<span class="tag '+(w?"warn":"")+'"><i></i>'+t+'</span>';
function summary(){
 const rows=cams.map((_,i)=>row(i)), ok=rows.filter(r=>r.source_ticks===100).length;
 const total=sum(rows,"occupancy"), flow=sum(rows,"flow"), warn=rows.filter(r=>r.display_active).length;
 const cards=[
  ["people","blue","Tổng số người",num(total,2),"người","Trung bình 10 giây · "+cams.length+" vùng"],
  ["flow","green","Lưu lượng",num(flow),"lượt","Qua vạch vàng · 10 giây"],
  ["video","violet","Nguồn đủ dữ liệu",ok,"/ "+cams.length,"Camera đủ 100 khung hình"],
  ["bell","orange","Vùng có cảnh báo",warn,"vùng",rows.filter(r=>r.flag).length+" vùng được AI đánh dấu"]
 ];
 $("kpis").innerHTML=cards.map(([k,h,t,v,u,s])=>'<div class="card"><div class="key">'+t+tile(k,h)+'</div><div class="num">'+v+'<small>'+u+'</small></div>'+muted(s)+'</div>').join("");
}
const colors=["#c7e5f9","#83c7ea","#43b9b1","#ffc372","#f38456"];
const zonePath=cam=>cam.paths.map(p=>"M"+p.map(x=>x.join(" ")).join("L")+"Z").join("");
function drawMap(){
 const shapes=cams.map(zonePath),labelXY=cams.map(c=>c.anchor);
 let layer="",badges="",pins="";
 cams.forEach((cam,i)=>{
  const r=row(i),d=r.density_m2,[x,y]=labelXY[i],active=i===selected;
  const fill=d==null?"#d6dce6":colors[Math.min(4,Math.floor(d*20))];
  const desc=cam.name+" · "+cam.zone+" · "+num(d,3)+" người/m²";
  layer+='<g class="zone" data-cam="'+i+'"><title>'+desc+'</title><path class="area" fill-rule="evenodd" d="'+shapes[i]+'" fill="'+fill+'" stroke="'+(active?"#263b67":"white")+'" stroke-width="'+(active?2:1)+'"/></g>';
  badges+='<g class="zone" role="button" tabindex="0" aria-label="'+desc+'" data-cam="'+i+'" transform="translate('+x+' '+y+')"><title>'+desc+'</title><rect class="badge" x="-36" y="-13" width="72" height="26" rx="7" fill="'+(active?"#152d5c":"white")+'" stroke="#a5b9d0"/><text font-size="13" font-weight="650" fill="'+(active?"white":"#1a3359")+'" text-anchor="middle" y="4.6">'+cam.name+'</text>'+(r.display_active?'<circle cx="34" cy="-10" r="6" fill="#ed782d" stroke="white" stroke-width="2"/>':'')+'</g>';
  const [px,py]=cam.pin;
  pins+='<g transform="translate('+px+' '+py+') rotate('+cam.angle+')" data-cam="'+i+'" class="zone"><title>'+cam.name+' · Hướng quan sát</title><path d="M4 0L37 -10L37 10Z" fill="#325cdf" opacity=".22"/><path d="M5 0H33l-7-5m7 5-7 5" fill="none" stroke="#284ebf" stroke-width="2"/><circle r="5" fill="#294ec4" stroke="white" stroke-width="2"/></g>';
 });
 let dots=$("dots").checked&&row(0).occupancy!=null?(data.points[row(0).last]||[]).map(([x,y])=>'<circle cx="'+x+'" cy="'+y+'" r="4.2" fill="#172746" stroke="white" stroke-width="1.5"/>').join(""):"";
 $("map").innerHTML='<svg viewBox="-53 -40 807 355" aria-label="Vùng phụ trách theo mặt bằng GD4"><rect width="720" height="240" rx="5" fill="#dfe7f1" fill-opacity=".55" stroke="#c4d1e2" stroke-dasharray="6 5"/>'+layer+pins+'<g pointer-events="none">'+dots+'</g>'+badges+'<g fill="#536782" font-size="13"><path d="M580 272v6h100v-6" fill="none" stroke="#536782" stroke-width="2"/><text x="620" y="270">5 m</text><text x="0" y="283">36 × 12 m</text></g></svg>';
}
function overlay(i){
 if(!$("lines").checked)return "";
 const marks=cams[i].lines.map(({x1,y1,x2,y2,inside_side,line_type})=>{
  const angle=Math.atan2(y2-y1,x2-x1)*180/Math.PI+(inside_side==="positive"?90:-90);
  const hue=line_type==="flow"?"#ffd43b":"#ff514e";
  return `<g stroke="${hue}" fill="${hue}" stroke-width="4" stroke-linecap="round">
   <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>
   <circle cx="${x1}" cy="${y1}" r="4"/><circle cx="${x2}" cy="${y2}" r="4"/>
   <path transform="translate(${(x1+x2)/2} ${(y1+y2)/2}) rotate(${angle})" fill="none" d="M0 0H48l-12 -8M48 0l-12 8"/>
  </g>`;
 }).join("");
 return '<svg class="overlay" viewBox="0 0 960 540" aria-hidden="true">'+marks+'</svg>';
}
function photo(i){
 const r=row(i);
 if(live&&r.frame==null)return '<div class="photo" style="display:grid;place-items:center;color:white">'+cams[i].name+' · Mất hình tại '+time(r.last)+'</div>';
 return '<button class="photo" data-zoom="'+i+'" aria-label="Phóng to '+cams[i].name+'"><img alt="Ảnh '+cams[i].name+'" src="'+src(i,r)+'">'+overlay(i)+'<b><i></i>'+cams[i].name+'</b><span class="clock">'+time(r.last)+'</span><span class="zoom">'+icons("zoom")+'</span></button>';
}
function monitor(){
 const r=row(selected),cam=selectedCam();
 $("camera").value=selected;
 $("photo").innerHTML=photo(selected);
 if(live)$("sql").textContent="Spark · Trung bình toàn ảnh "+cam.name+" trong 10 giây  "+num(r.camera_avg,2)+" người";
 $("cameraInfo").innerHTML='<div class="stat">'+datum("Vùng "+cam.zone,num(r.occupancy,2)+" người")+datum("Người/m²",num(r.density_m2,3))+datum("Lượt thuận / ngược",num(r.FORWARD)+" / "+num(r.REVERSE))+'</div>';
}
function chart(){
 const cam=selectedCam(),key=$("metric").value,nd=key==="density_m2"?3:key==="flow"?0:2;
 $("historyTitle").textContent="Lịch sử · "+cam.name;
 const values=cam.rows.slice(Math.max(0,idx-29),idx+1);
 const w=Math.max(290,$("history").clientWidth),step=(w-77)/Math.max(1,values.length-1);
 const top=Math.max(.001,...values.map(r=>r[key]||0)),scale=key==="density_m2"?100:1,cap=Math.ceil(top*scale)/scale;
 let html='<svg viewBox="0 0 '+w+' 146"><defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="#4878fa" stop-opacity=".27"/><stop offset="1" stop-color="#4878fa" stop-opacity=".015"/></linearGradient></defs>';
 for(let i=0;i<4;i++){
  let y=14+i*34;
  html+='<path d="M46 '+y+'H'+(w-20)+'" stroke="#e1e7f0" stroke-dasharray="4 4"/><text x="37" y="'+(y+4)+'" font-size="11" fill="#667891" text-anchor="end">'+num(cap*(3-i)/3,nd===3?3:1)+'</text>';
 }
 let section=[];
 const flush=()=>{
  if(!section.length)return;
  const d="M"+section.map(v=>v.join(",")).join("L");
  html+='<path d="'+d+'V116H'+section[0][0]+'Z" fill="url(#fade)"/><path d="'+d+'" fill="none" stroke="#315ee2" stroke-width="2.6" stroke-linejoin="round"/>';
  section=[];
 };
 values.forEach((r,i)=>{
  const x=49+step*i,v=r[key],y=116-102*v/cap;
  if(v==null)flush();else section.push([x,y]);
  if(i===values.length-1||i%Math.max(1,Math.ceil((values.length-1)/Math.floor(w/87)))===0&&(values.length-1-i)*step>53)
   html+='<text y="139" font-size="11.5" text-anchor="middle" fill="#60708a" x="'+x+'">'+time(r.last+1)+'</text>';
 });
 flush();
 values.forEach((r,i)=>{
  const x=49+step*i,v=r[key],y=116-102*v/cap;
  if(v!=null)html+='<circle r="'+(i===values.length-1?4.8:2.7)+'" cx="'+x+'" cy="'+y+'" fill="#315ee2" stroke="white" stroke-width="1.2"/>';
  html+='<rect width="'+Math.min(54,step)+'" x="'+(x-Math.min(54,step)/2)+'" height="125" fill="transparent" style="cursor:pointer" data-bin="'+(idx-values.length+1+i)+'" data-tip="'+time(r.last+1)+' · '+num(v,nd)+'"/>';
 });
 $("history").innerHTML=html+'</svg><span id="tip" hidden></span>';
 const cur=row(selected);
 $("forecast").innerHTML=cur.mean_1m==null||cur.flow_confirmed_1m==null?muted("Cần 60 giây liên tục trong cùng tập để dự báo."):'<div class="stat">'+datum("Trung bình trong vùng",num(cur.mean_1m,2)+" người")+datum("Tổng lượt qua vạch vàng",num(cur.flow_confirmed_1m*horizon)+" lượt")+'</div>'+muted("Ước lượng từ 60 giây trước · GD5.2");
 document.querySelectorAll("[data-min]").forEach(b=>b.classList.toggle("active",Number(b.dataset.min)===horizon));
}
function reason(e){
 const x=e.value,t=e.threshold;
 switch(e.kind){
 case "FOREST":return "Isolation Forest · "+num(x,3)+" > "+num(t,3);
 case "POSSIBLE_GATHERING":return "Cụm gần nhau · ít nhất "+num(x)+" khung mỗi khoảng";
 case "POSSIBLE_COUNTERFLOW":return num(x)+" lượt ngược chiều chính · ngưỡng "+num(t);
 case "DENSITY_SPIKE":return "Tăng "+num(x,3)+" người/m² · ngưỡng "+num(t,3);
 default:return "Giảm "+num(100*x,1)+"% · thử nghiệm";
 }
}
function eventItem(e,full){
 const [name,icon,hue]=kinds[e.kind];
 return '<button class="event" data-event="'+events.indexOf(e)+'">'+tile(icon,hue)+'<span>'+name+'<small>'+e.cam+' · '+reason(e)+'</small></span><span class="eventTime">'+time(e.tick)+(full?'<small>Phát '+time(e.emitted)+'</small>':'')+'</span>'+icons("arrow")+'</button>';
}
function filtered(){
 return events.filter(e=>(!$("filterCam").value||e.cam===$("filterCam").value)&&(!$("filterType").value||e.kind===$("filterType").value));
}
function log(){
 const items=filtered();
 $("logTitle").textContent="Toàn phiên · "+items.length+" mục";
 $("list").innerHTML=items.map(e=>eventItem(e,true)).join("")||'<div class="empty">Không có sự kiện theo bộ lọc này.</div>';
}
function detail(){
 $("details").innerHTML='<table><thead><tr>'+["Camera","Vùng","Nguồn","Diện tích m²","Người","Người/m²","Vào / ra","Thuận / ngược","Điểm AI","Tình trạng"].map(v=>'<th>'+v+'</th>').join("")+'</tr></thead><tbody>'+cams.map((c,i)=>{
  const r=row(i),a=names(r.display_active);
  const cells=['<button data-cam="'+i+'" class="link">'+c.name+'</button>',c.zone,state(r),num(c.area,2),num(r.occupancy,2),num(r.density_m2,3),num(r.IN)+" / "+num(r.OUT),num(r.FORWARD)+" / "+num(r.REVERSE),num(r.score,3)+(r.flag?" ●":""),tag([r.status==="NO_DATA"?"Thiếu dữ liệu":"",a,r.flag?"AI đánh dấu":""].filter(Boolean).join(" · ")||"Đã quan sát",a||r.flag||r.status==="NO_DATA")];
  return '<tr class="'+(i===selected?"selected":"")+'">'+cells.map(v=>'<td>'+v+'</td>').join("")+'</tr>';
 }).join("")+'</tbody></table>';
}
function wall(){
 $("wall").innerHTML=cams.map((cam,i)=>{
  const r=row(i);
  return '<section class="card"><div class="bar"><h2>'+cam.name+' · '+cam.zone+'</h2>'+tag(state(r),r.source_ticks!==100)+'</div>'+photo(i)+'<div class="bar"><div>'+num(r.occupancy,2)+' người · '+num(r.flow)+' lượt'+muted(r.score==null?"Chưa có điểm AI":"Điểm AI "+num(r.score,3)+(r.flag?" · Bất thường":""))+'</div><button data-cam="'+i+'" class="link">Chi tiết →</button></div></section>';
 }).join("");
}
function render(){
 const r=row(0);
 $("time").textContent=time(now());
 $("seek").value=idx;
 $("seek").title=time(r.start_tick)+" – "+time(now());
 $("notice").textContent=r.status!=="NO_DATA"?"":live?"Thiếu khung hình. Tạm ngừng tổng hợp vùng.":idx===last?"Cuối phiên chỉ có 8,3 giây. Không đủ dữ liệu để tổng hợp.":"CAM07 thiếu khung tại 13:57,8. Không đủ dữ liệu hợp nhất. Giữ cảnh báo đang mở.";
 if(official&&idx===last)$("notice").textContent="Phiên 35 phút dùng lại 1,7 giây đầu để hoàn tất cửa sổ cuối.";
 if(official&&r.start_tick===19200&&selectedCam().name==="CAM07"&&page==="home")
  $("notice").textContent="CAM07 · Bản H xác nhận thêm một lượt thuận ở 32:00,1. Ảnh bên dưới chụp cuối khoảng 10 giây.";
 document.querySelectorAll("[data-step]").forEach(b=>b.disabled=idx+Number(b.dataset.step)<0||idx+Number(b.dataset.step)>last);
 if(page==="home"){
  summary();drawMap();monitor();chart();detail();
  $("recent").innerHTML=events.filter(e=>e.tick<=now()).slice(0,4).map(e=>eventItem(e,false)).join("")||'<div class="empty">Chưa có cảnh báo ở mốc này.</div>';
 }else if(page==="cams")wall();else log();
}
function show(name){
 page=name;
 for(const [id,title] of Object.entries({home:"Tổng quan quảng trường",cams:cams.length+" camera đồng bộ",log:"Nhật ký cảnh báo"})){
  $(id).hidden=id!==name;
  if(id===name)$("heading").textContent=title;
 }
 document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("active",b.dataset.tab===name));
 $("export").innerHTML=icons("download")+"<span>"+(name==="log"?"Xuất nhật ký":"Xuất dữ liệu")+"</span>";
 render();
}
function stop(){
 clearInterval(timer);timer=null;
 $("play").innerHTML=icons("play");
 $("play").title="Phát lại";
}
function jump(i){
 stop();idx=Math.max(0,Math.min(last,i));render();
}
function play(){
 if(idx===last)jump(0);
 timer=setInterval(()=>{if(idx<last){idx++;render()}if(idx===last)stop()},10000/Number($("speed").value));
 $("play").innerHTML=icons("pause");$("play").title="Tạm dừng";
}
function openDialog(content){
 stop();$("content").innerHTML=content;$("dialog").showModal();$("dialog").scrollIntoView({block:"nearest"});
}
function download(){
 let rows=page==="log"?[["camera","window_end","emitted","type","value","threshold"],...filtered().slice().reverse().map(e=>[e.cam,time(e.tick),time(e.emitted),e.kind,e.value,e.threshold])]:
 [["camera","zone","start_tick","stop_tick","source_ticks","occupancy","density_m2","IN","OUT","FORWARD","REVERSE","mean_60s","flow_next_"+horizon+"m","score","flag","display_active","status"],
 ...cams.flatMap(c=>c.rows.slice(0,idx+1).map(r=>[c.name,c.zone,r.start_tick,r.last+1,r.source_ticks,r.occupancy,r.density_m2,r.IN,r.OUT,r.FORWARD,r.REVERSE,r.mean_1m,r.flow_confirmed_1m==null?null:r.flow_confirmed_1m*horizon,r.score,r.flag,r.display_active,r.status]))];
 if(data.counter)rows.forEach((r,i)=>r.unshift(...(i?[data.session,data.counter,data.imgsz]:["session","counter","imgsz"])));
 const csv=rows.map(r=>r.map(x=>'"'+String(x??"").replaceAll('"','""')+'"').join(",")).join("\r\n");
 const a=document.createElement("a");
 a.href=URL.createObjectURL(new Blob(["\uFEFF",csv],{type:"text/csv;charset=utf-8"}));
 a.download=(data.counter?data.session:"plaza-01")+"-"+page+"-"+now()+".csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
function initOfficial(){
 const m=data.measured, scores=data.scores, photoScore=data.photoScore;
 const pct=s=>num(100*s.f1,2)+"%";
 document.title="Plaza 01 · Demo H · 7 camera";
 document.querySelector(".source").innerHTML="<i></i>Phát lại · Bản H";
 document.querySelector(".heading .muted").textContent="Plaza 01 · YOLO26n V7 · 640 FP16 · 7 camera × 10 ảnh/giây";
 document.querySelector(".end").textContent=time(data.ticks);
 $("seek").max=last;
 const btn=$("benchmark");
 btn.hidden=false;
 btn.textContent="F1 "+pct(scores.test)+" · 7 clip";
 btn.title="Mở kết quả đánh giá bản H";
 btn.onclick=()=>{
  const scopes=[["7 clip kiểm tra",scores.test],["CAM07 · 1 clip",scores.cam07],["14 clip hiệu chỉnh",scores.calibration],["Cả 21 clip",scores.all]];
  const table=scopes.map(([name,s])=>'<tr><td>'+name+'</td><td>'+s.tp+'/'+s.reference+'</td><td>'+s.fp+'</td><td>'+s.fn+'</td><td><strong>'+pct(s)+'</strong></td></tr>').join("");
  openDialog('<h2>Đếm qua vạch · Bản H</h2><p>Nhóm ghép từng lượt theo vạch, hướng và thời điểm trong ±0,5 giây. Nhóm đã xem lỗi của 7 clip kiểm tra khi cải tiến H.</p>'+
   '<div class="scroll"><table class="report-table"><thead><tr><th>Phạm vi</th><th>Khớp</th><th>Thừa</th><th>Thiếu</th><th>F1</th></tr></thead><tbody>'+table+'</tbody></table></div>'+
   '<p>CAM07 là một trong 7 clip kiểm tra. Nhãn chốt theo Nguyên gồm cả lượt qua biên đỏ và lượt qua vạch vàng.</p>'+
   '<h3>Đếm vùng · Phép thử riêng trên ảnh</h3><p>V7 đếm đúng '+photoScore.exact+'/'+photoScore.images+' ảnh kiểm tra. MAE '+num(photoScore.mae,3)+' người/ảnh · RMSE '+num(photoScore.rmse,3)+'.</p>'+
   '<h3>Phiên cục bộ 35 phút</h3><p>'+num(m.images)+' ảnh nguồn · '+num(m.fps,4)+' ảnh/giây · '+m.complete_windows+'/'+m.windows+' cửa sổ đủ ảnh.</p>'+
   '<p>P95 xử lý lô là '+num(m.worker_p95_ms,2)+' ms. P95 từ ảnh cuối đến khi xuất cửa sổ là '+num(m.window_p95_s,3)+' giây. Phép đo này chưa bao gồm Kafka, Flink, lưu trữ dịch vụ hay trình duyệt.</p>'+
   '<button class="replay-jump" id="jumpH">Xem CAM07 · 32:00–32:10 →</button>');
  $("jumpH").onclick=()=>{
   $("dialog").close();selected=cams.findIndex(c=>c.name==="CAM07");
   idx=cams[0].rows.findIndex(r=>r.start_tick===19200);show("home");
   document.querySelector("header").scrollIntoView({block:"start"});
  };
 };
 $("help").onclick=()=>openDialog('<h2>Phiên Plaza 01 · Bản H</h2><p>'+data.session+' · 35 phút phát lại. Mỗi cửa sổ hiển thị một ảnh cuối kỳ cho từng camera. Tốc độ phát lại chỉ điều khiển thanh thời gian.</p>'+
  '<p>Vạch đỏ đo vào và ra, vạch vàng đo thuận và ngược. Tổng lưu lượng trên màn hình chỉ cộng hai hướng của vạch vàng. Người trong vùng là trung bình 10 giây. Chấm trên bản đồ thể hiện vị trí ở khung cuối.</p>'+
  '<p>H kiểm tra thêm vùng phía trên CAM07 khi có người đi sát nhau. Ảnh phụ không cộng vào số người trong vùng hay tốc độ xử lý ảnh nguồn.</p>'+
  '<p>CAM07 thiếu một ảnh ở 13:57,8. Các chỉ số thiếu dữ liệu để trống. Cửa sổ cuối dùng lại 1,7 giây đầu video. Phần chờ xác nhận thêm 2 giây nằm ngoài thời gian đo.</p>'+
  '<p>Nhật ký có '+events.length+' cảnh báo, trong đó '+events.filter(e=>e.kind==="FOREST").length+' đợt từ Isolation Forest. Dự báo trên màn hình ngoại suy từ 60 giây trước.</p>');
 document.querySelector("footer").textContent="SE363 · "+data.session+" · Kết quả cục bộ đã ghi · Mỗi mốc cách nhau 10 giây";
}
$("help").innerHTML=icons("info");
$("help").onclick=()=>openDialog('<h2>Đọc dữ liệu Plaza 01</h2><p>Phiên đã ghi dài 34 phút 58,3 giây. Thanh thời gian chọn cuối cửa sổ 10 giây. Ảnh và chấm trên bản đồ lấy ở khung cuối. Màu vùng theo mật độ trung bình, vòng cam chỉ vùng có cảnh báo. Mũi tên xanh là hướng nhìn. CAM01 và CAM04 ở gần cùng vị trí.</p><p>Vạch đỏ đo vào và ra một phần biên. Vạch vàng đo thuận và ngược. Một người có thể qua nhiều vạch. Dự báo lấy trung bình số người và tổng lượt xác nhận trong phút qua, ngoại suy cho 1, 3 hoặc 5 phút.</p><p>Nhật ký gồm 62 cảnh báo theo luật, 68 đợt Isolation Forest và 2 cảnh báo nghi đếm thiếu thử nghiệm. Các nguồn có thể trùng nhau. Điểm AI lớn hơn '+num(data.threshold,5)+' gợi ý cần xem lại. Điểm này không phải xác suất.</p><p>Nhật ký sắp theo cuối cửa sổ. Giờ phát có thể muộn hơn 2 giây. Dữ liệu thiếu được để trống, cảnh báo theo luật chờ 2 cửa sổ phục hồi. Luật GD5.3 và điểm AI vẫn có thể dùng 99/100 khung.</p>');
$("dialog").onclick=e=>{if(e.target===$("dialog"))$("dialog").close()};
$("close").onclick=()=>$("dialog").close();
$("export").onclick=download;
function menus(){
 $("camera").innerHTML=cams.map((c,i)=>opt(i,c.name+" · "+c.zone)).join("");
$("filterCam").innerHTML=opt("","Tất cả camera")+cams.map(c=>opt(c.name,c.name)).join("");
}
$("filterType").innerHTML=opt("","Tất cả loại")+Object.entries(kinds).map(([k,v])=>opt(k,v[0])).join("");
$("filterCam").onchange=$("filterType").onchange=log;
$("camera").onchange=e=>{selected=Number(e.target.value);render()};
$("dots").onchange=drawMap;
$("lines").onchange=monitor;
$("play").onclick=()=>timer?stop():play();
$("seek").oninput=e=>jump(Number(e.target.value));
$("speed").onchange=()=>{if(timer){stop();play()}};
$("metric").onchange=chart;
$("history").onmousemove=e=>{
 const tip=$("tip");tip.hidden=!e.target.dataset.tip;
 if(!tip.hidden){tip.textContent=e.target.dataset.tip;tip.style.left=Math.max(0,Math.min($("history").clientWidth-120,e.clientX-$("history").getBoundingClientRect().left-48))+"px"}
};
$("history").onmouseleave=()=>{$("tip").hidden=true};
document.querySelectorAll("[data-step]").forEach(b=>{
 b.innerHTML=icons(b.dataset.step==="1"?"next":"prev"); b.onclick=()=>jump(idx+Number(b.dataset.step));
});
document.querySelector(".legend").innerHTML="<span>Người/m²</span>"+colors.map((c,i)=>'<span><i style="background:'+c+'"></i>'+(i===4?"≥ ":"")+num(i*.05,2)+'</span>').join("");
document.addEventListener("click",e=>{
 const el=e.target.closest("[data-tab],[data-cam],[data-zoom],[data-bin],[data-min],[data-event]");
 if(!el)return;
 const d=el.dataset;
 if(d.tab){stop();show(d.tab)}
 if(d.min){horizon=Number(d.min);chart()}
 if(d.bin!=null)jump(Number(d.bin));
 if(d.cam!=null){selected=Number(d.cam);show("home");$("photo").scrollIntoView({block:"nearest"})}
 if(d.event!=null){const event=events[Number(d.event)];stop();idx=cams[0].rows.findIndex(r=>r.last+1===event.tick);selected=cams.findIndex(c=>c.name===event.cam);show("home");$("heading").scrollIntoView()}
 if(d.zoom!=null){
  const i=Number(d.zoom),r=row(i);
  openDialog('<h2>'+cams[i].name+' · '+time(r.last)+'</h2><div class="large"><img alt="Ảnh đồng bộ" src="'+src(i,r)+'">'+overlay(i)+'</div><p>Khung nguồn '+r.frame+' · '+state(r)+' · Điểm AI '+num(r.score,3)+'</p>'+($("lines").checked?muted("Mũi tên đỏ chỉ hướng vào, mũi tên vàng chỉ hướng thuận."):"")+muted(names(r.display_active)||"Không có cảnh báo theo luật"));
 }
});
document.addEventListener("error",e=>{
 if(e.target.tagName==="IMG")e.target.outerHTML='<div class="empty">Ảnh chưa sẵn sàng</div>';
},true);
document.addEventListener("keydown",e=>{
 if(e.target.matches("g[data-cam]")&&["Enter"," "].includes(e.key)){
  e.preventDefault();selected=Number(e.target.dataset.cam);render()
 }
});
window.addEventListener("resize",()=>{if(last>=0&&page==="home")chart()});
const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve));
async function refresh(){
 const source=document.querySelector(".source");
 try{
  const res=await fetch("/live",{cache:"no-store"});
  if(!res.ok)throw Error(res.status===404?"Đang chờ phiên GD6.2":"Mất kết nối dữ liệu");
  const next=await res.json(), reset=next.session!==data?.session;
  if(!next.recovery&&(reset||next.counter!==data?.counter)){
   const profile=next.counter?" · Bộ đếm "+next.counter+(next.imgsz?" · "+next.imgsz:""):"";
   document.querySelector(".heading .muted").textContent=next.session+" · YOLO26n V7"+profile+" · "+next.cameras.length+" vùng phụ trách";
  }
  if(reset){
   stop();last=-1;selected=next.cameras.length-1;idx=0;page="home";$("dialog").close();
   data=next;cams=data.cameras;events=data.events;menus();
   document.querySelector(".breakdown h2").textContent="Chi tiết "+cams.length+" vùng";
   document.querySelector(".end").textContent=time(data.ticks);
   $("heading").textContent="Đang chờ cửa sổ đầu tiên";
   document.querySelectorAll("#home,#cams,#log,.player,nav,.actions").forEach(x=>x.style.display="none");
  }
  source.textContent=next.recovery?"GD6.3 · Thử mất nguồn":next.phase==="failed"?"Phiên bị gián đoạn":next.done?"Phiên đã kết thúc":
   next.phase==="done"?"Đang đối chiếu kết quả":"Đang nhận · Kafka và Spark";
  if(!next.cameras[0].rows.length)return;
  if(!reset&&next.end===data.end&&last>=0)return;
  document.querySelectorAll("#home,#cams,#log,.player,nav,.actions").forEach(x=>x.style.display="");
  const follow=last<0||idx===last;
  data=next;cams=data.cameras;events=data.events;
  last=cams[0].rows.length-1;$("seek").max=last;
  if(follow)idx=last;
  if(next.recovery&&reset){
   idx=Math.min(1,last);
   document.querySelector(".heading .muted").textContent="GD6.3 · CAM07 mất hình 02:10–02:20 · Bấm tiến 10 giây để xem khi có hình trở lại";
  }
  show(page);
  if(!next.recovery&&page==="home"&&follow){
   const img=$("photo").querySelector("img");
   if(img&&row(selected).frame!=null)await img.decode();
   await frame();await frame();
   if(idx===last&&page==="home"&&document.visibilityState==="visible"&&!$("dialog").open)
    await fetch("/paint/"+data.session+"/"+now()+"?painted="+Date.now(),{method:"POST"});
  }
 }catch(e){source.textContent=e.message;console.error(e)}
 finally{if(!data?.recovery)setTimeout(refresh,data?.done||data?.phase==="failed"?3000:500)}
}
if(live){
 document.querySelectorAll("#home,#cams,#log,.player,nav,.actions").forEach(x=>x.style.display="none");
 document.querySelector(".heading .muted").textContent="Plaza 01 · Kafka → YOLO26n V7 → Spark → PostgreSQL";
 $("heading").textContent="Theo dõi luồng camera";
 document.querySelector("footer").textContent="SE363 · Chỉ tính các vùng có nguồn trong phiên. Cửa sổ 10 giây, chờ thêm 2 giây xác nhận qua vạch.";
 $("cameraInfo").insertAdjacentHTML("afterend",'<p class="muted" style="margin-top:12px" id="sql"></p>');
 $("help").onclick=()=>openDialog("<h2>Luồng trực tiếp</h2><p>Camera phát video đã ghi qua Kafka. Mỗi 10 giây, dashboard nhận một ảnh cuối kỳ cùng số liệu đã đối chiếu với Spark và PostgreSQL. Với ít hơn 7 nguồn, chỉ hiển thị vùng phụ trách của các camera đang chạy. Phục hồi vùng giao chỉ bật khi có đủ 7 góc nhìn.</p><p>Mũi tên đỏ chỉ hướng vào và mũi tên vàng chỉ hướng thuận. Cần 60 giây lịch sử để dự báo và 70 giây để có điểm AI đầu tiên. Tua tới cuối để theo dõi cập nhật mới.</p>");
 refresh();
}else{if(official)initOfficial();menus();stop();show("home")}
