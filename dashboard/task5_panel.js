
// Predictions are indexed by the time they were made, not the time they mature.
const methods = {
 ensemble:"Ensemble có trọng số", gru:"GRU", moving_average:"Moving Average · 60 s",
 arima:"ARIMA", lightgbm:"LightGBM", gru_lightgbm:"GRU + LightGBM",
 equal4:"Trung bình 4 mô hình", last_10s:"Giữ mức 10 s gần nhất", ewma_60s:"EWMA · 60 s"
};
const splitLabel = {train:"Tập huấn luyện",val:"Tập xác thực",test:"Tập kiểm tra",live:"Luồng camera"};
const picks = {a:"ensemble",b:"gru"};
const metricIndex = ()=>Number($("fc-metric").value);
const chartRows = 48;

function realized(rows, origin, end, minutes, metric){
 const stop=origin+6*minutes;
 if(stop>end)return null;
 let value=0;
 for(let j=origin+1;j<=stop;j++){
  const r=rows[j], count=metric?r?.referenceFlow:r?.occupancy;
  if(!r || r.segment!==rows[origin].segment || r.start_tick!==rows[j-1].last+1 ||
     r.source_ticks!==100 || r.valid_ticks!==100 || r.last!==r.start_tick+99 ||
     r.status==="NO_DATA" || !Number.isFinite(count))return null;
  value+=count;
 }
 return metric?value:value/(6*minutes);
}

function forecastSeries(){
 const rows=selectedCam().rows, series=[];
 for(let i=idx;i>=0 && series.length<chartRows;i--){
  const r=rows[i], forecasts=r.predictions?.[horizon];
  if(!forecasts || r.segment!==rows[idx].segment || (i<idx && r.last+1!==rows[i+1].start_tick))break;
  series.unshift({tick:r.last+1,forecasts,actual:realized(rows,i,idx,horizon,metricIndex())});
 }
 return series;
}

function scores(series){
 const paired=series.filter(p=>p.actual!=null);
 const stats={};
 for(const k of Object.keys(methods)){
  const errors=paired.map(p=>p.forecasts[k][metricIndex()]-p.actual);
  stats[k]={
   mae:errors.length?errors.reduce((a,b)=>a+Math.abs(b),0)/errors.length:null,
   rmse:errors.length?Math.sqrt(errors.reduce((a,b)=>a+b*b,0)/errors.length):null
  };
 }
 return {stats,count:paired.length};
}

function plotForecast(series){
 const box=$("fc-chart");
 box.onpointermove=box.onpointerleave=box.onkeydown=box.onblur=null;
 if(!series.length){
  const seconds=row(selected).historySize*10;
  const previous=selectedCam().rows.slice(0,idx).findLastIndex(r=>r.predictions?.[horizon]);
  const back=previous<0?"":'<button class="link" data-bin="'+previous+'">Xem mốc gần nhất có dự báo · '+time(selectedCam().rows[previous].last+1)+'</button>';
  box.innerHTML='<div class="fc-empty">Cần 60 giây dữ liệu liên tục trong cùng một tập.<br>Đã có '+seconds+' giây hợp lệ.'+back+'</div>';
  return;
 }
 const w=Math.max(250,box.clientWidth), left=39, right=w-23, bottom=177;
 const lines=[
  [methods[picks.a],"var(--a)",series.map(p=>p.forecasts[picks.a][metricIndex()])],
  [methods[picks.b],"var(--b)",series.map(p=>p.forecasts[picks.b][metricIndex()])],
  ["Đối chiếu","var(--obs)",series.map(p=>p.actual)]
 ];
 const top=Math.max(0.1,...lines.flatMap(l=>l[2]).filter(Number.isFinite));
 const step=Math.pow(10,Math.floor(Math.log10(top/4)));
 const limit=Math.ceil(top*1.06/4/step)*step*4;
 const n=series.length, dx=(right-left)/Math.max(n-1,1);
 const x=i=>n===1?(left+right)/2:left+i*dx, y=v=>bottom-163*v/limit;
 const pending=series.findIndex(p=>p.tick+horizon*600>now());
 let svg='<svg viewBox="0 0 '+w+' 210" role="img" aria-label="Dự báo và số đếm đối chiếu theo thời điểm dự báo">';
 if(pending>=0){
  const start=pending===0?left:x(pending)-dx/2;
  svg+='<rect x="'+start+'" y="8" width="'+(right-start)+'" height="169" fill="#f1f4fa"/>';
 }
 for(let j=0;j<=4;j++){
  const v=limit*j/4, pos=y(v);
  svg+='<path d="M'+left+' '+pos+'H'+right+'" stroke="#dfe5ee" stroke-dasharray="4 4"/>'+
    '<text x="'+(left-9)+'" y="'+(pos+4)+'" text-anchor="end" font-size="11.5" fill="#59708c">'+num(v,step>=1?0:step>=0.1?1:2)+'</text>';
 }
 const stride=Math.max(1,Math.ceil(72/dx));
 series.forEach((p,i)=>{
  if(i===n-1 || (i%stride===0 && right-x(i)>55))
   svg+='<text x="'+x(i)+'" y="200" text-anchor="middle" font-size="11.5" fill="#59708c">'+time(p.tick)+'</text>';
 });
 lines.forEach(([,ink,values],k)=>{
  let path="", dots="";
  values.forEach((v,i)=>{
   if(v==null)return;
   path+=(values[i-1]==null?"M":"L")+x(i)+","+y(v);
   const end=values[i+1]==null;
   dots+='<circle cx="'+x(i)+'" cy="'+y(v)+'" r="'+(end?4.4:n>25?1.5:2.7)+'" fill="'+ink+'" stroke="white" stroke-width="'+(end?1.5:0.4)+'"/>';
  });
  if(path)svg+='<path d="'+path+'" stroke="'+ink+'" stroke-width="2.4" fill="none" stroke-linejoin="round" '+(k===2?'stroke-dasharray="5 4"':'')+'/>'+dots;
 });
 box.innerHTML=svg+'<path id="fc-cursor" stroke="#8597b3" stroke-dasharray="3 3"/></svg><div class="fc-tip" role="status" hidden></div>';
 const tip=box.querySelector(".fc-tip");
 let cursor=n-1;
 function highlight(i){
  cursor=Math.min(n-1,Math.max(0,i));
  const p=series[cursor];
  $("fc-cursor").setAttribute("d","M"+x(cursor)+" 7V"+bottom);
  tip.innerHTML="<b>"+time(p.tick)+" – "+time(p.tick+600*horizon)+"</b>"+
   lines.map(([label,,values])=>"<div><span>"+label+"</span><b>"+num(values[cursor],2)+"</b></div>").join("");
  tip.hidden=false;
  const pos=x(cursor)>w/2?x(cursor)-tip.offsetWidth-10:x(cursor)+10;
  tip.style.left=Math.max(0,Math.min(pos,w-tip.offsetWidth))+"px";
 }
 box.onpointermove=e=>highlight(Math.round((e.clientX-box.getBoundingClientRect().left-left)/dx));
 box.onkeydown=e=>{
  if(["ArrowLeft","ArrowRight"].includes(e.key)){
   e.preventDefault();
   highlight(cursor+(e.key==="ArrowLeft"?-1:1));
  }
 };
 box.onpointerleave=box.onblur=()=>{tip.hidden=true;$("fc-cursor").removeAttribute("d")};
}

function renderPrediction(){
 const r=row(selected), series=forecastSeries(), {stats,count}=scores(series);
 const metric=metricIndex(), unit=metric?"lượt":"người", until=now()+600*horizon;
 const current=r.predictions?.[horizon];
 $("fc-camera").value=selected;
 document.querySelectorAll("#fc-period button").forEach(b=>{
  b.classList.toggle("active",Number(b.dataset.min)===horizon);
  b.setAttribute("aria-pressed",String(Number(b.dataset.min)===horizon));
 });
 $("fc-until").textContent="Từ "+time(now())+" đến "+time(until);
 for(const side of ["a","b"]){
  const k=picks[side];
  $("fc-"+side).value=k;
  $("fc-val-"+side).textContent=num(current?.[k][metric],2);
  $("fc-err-"+side).textContent="MAE  "+num(stats[k].mae,2);
 }
 document.querySelectorAll(".fc-unit").forEach(s=>s.textContent=unit);
 $("fc-key").innerHTML=[["a",methods[picks.a]],["b",methods[picks.b]],["obs","Số đếm đối chiếu"]]
  .map(([k,label])=>'<span style="--ink:var(--'+k+')">'+label+'</span>').join("");
 plotForecast(series);
 $("fc-quality").textContent=current?"Trục ngang là lúc đưa ra dự báo. Vùng tô nhạt chưa có đủ dữ liệu đối chiếu.":"";
 const delta=stats[picks.a].mae-stats[picks.b].mae;
 const diff=Math.abs(delta)<0.005?"Hai mô hình có MAE chênh lệch dưới 0,005 "+unit:
  methods[delta<0?picks.a:picks.b]+" có MAE thấp hơn "+num(Math.abs(delta),2)+" "+unit;
 $("fc-delta").textContent=count?diff+" trên "+count+" mốc đã đối chiếu của "+selectedCam().name+".":current?
  "Chưa có mốc nào đủ "+horizon+" phút để tính sai số.":"";
 $("fc-status").innerHTML=tag(splitLabel[r.segment],r.segment==="train");
 $("fc-cam-name").textContent=selectedCam().name+" · "+selectedCam().zone;
 $("fc-photo").innerHTML=photo(selected);
 $("fc-observed").innerHTML=datum("Trong vùng · 10 s",num(r.occupancy,2)+" người")+
  datum("Qua vạch · 10 s",num(r.referenceFlow)+" lượt")+datum("Lịch sử",r.historySize*10+" / 60 s");
 const boundary=live?data.ticks-20:({train:12600,val:16800,test:data.ticks})[r.segment];
 $("fc-context").innerHTML="<p><b>"+(metric?"Tổng lượt qua vạch vàng":"Số người trung bình trong vùng")+
  "</b> trong "+horizon+" phút tới, tính từ 60 giây vừa qua.</p><p>Đối chiếu bằng số đếm từ video"+(live?" sau 2 giây chờ xác nhận":" của YOLO26n V7")+". Sai số này được tính theo số đếm tự động.</p>"+
  (current && until>boundary?"<p><b>Vượt phạm vi dữ liệu.</b> Dự báo này không đủ thời gian đối chiếu trong "+(live?"phiên":"tập")+" hiện tại.</p>":"")+
  '<button class="link" data-cam="'+selected+'">Xem tổng quan camera →</button>';
 $("fc-count").textContent=count+" / "+series.length+" mốc đã đối chiếu · "+(metric?"Lượt qua vạch":"Số người trong vùng");
 $("fc-body").innerHTML=Object.entries(methods).map(([key,label])=>{
  const side=key===picks.a?"a":key===picks.b?"b":"";
  const tools=["a","b"].map(s=>'<button data-pick-model="'+key+'" data-side="'+s+'" class="'+(side===s?"on-"+s:"")+'" aria-label="Chọn '+label+' làm mô hình '+s.toUpperCase()+'" aria-pressed="'+(side===s)+'">'+s.toUpperCase()+'</button>').join("");
  return '<tr data-pick="'+side+'"><td>'+label+'</td><td>'+num(current?.[key][0],2)+'</td><td>'+num(current?.[key][1],2)+
   '</td><td>'+num(stats[key].mae,2)+'</td><td>'+num(stats[key].rmse,2)+'</td><td><div class="fc-tools">'+tools+'</div></td></tr>';
 }).join("");
 $("fc-explain").textContent="MAE và RMSE đo sai số theo "+unit+" trên các mốc đã có đủ dữ liệu đối chiếu trong biểu đồ, tối đa 48 mốc. Càng thấp càng tốt. Dấu — nghĩa là chưa đủ dữ liệu.";
 $("export").disabled=!series.length;
}

function chooseForecast(side, key){
 const other=side==="a"?"b":"a";
 if(key===picks[other])picks[other]=picks[side];
 picks[side]=key;
 renderPrediction();
}
function forecastMenus(){
 menus();
 $("fc-camera").innerHTML=cams.map((c,i)=>opt(i,c.name)).join("");
 $("seek").max=last;
}
for(const side of ["a","b"]){
 const select=$("fc-"+side);
 select.innerHTML=Object.entries(methods).map(([key,label])=>opt(key,label)).join("");
 select.onchange=()=>chooseForecast(side,select.value);
}
$("fc-camera").onchange=e=>{selected=Number(e.target.value);renderPrediction()};
$("fc-metric").onchange=renderPrediction;
$("fc-body").onclick=e=>{
 const b=e.target.closest("[data-pick-model]");
 if(b)chooseForecast(b.dataset.side,b.dataset.pickModel);
};
window.addEventListener("resize",()=>{if(page==="predict" && last>=0)plotForecast(forecastSeries())});

$("export").onclick=()=>{
 if(page!=="predict")return download();
 const columns=["camera","segment","origin_tick","end_tick","minutes","metric","model_a","forecast_a","model_b","forecast_b","observed"];
 const rows=forecastSeries().map(p=>[selectedCam().name,row(selected).segment,p.tick,p.tick+600*horizon,horizon,
  metricIndex()?"flow":"mean_occupancy",picks.a,p.forecasts[picks.a][metricIndex()],picks.b,p.forecasts[picks.b][metricIndex()],p.actual]);
 if(!rows.length)return;
 const file=new Blob([[columns,...rows].map(r=>r.join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
 const a=document.createElement("a");
 a.download="forecast-"+selectedCam().name+"-"+horizon+"m-"+now()+".csv";
 a.href=URL.createObjectURL(file);a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
const originalHelp=$("help").onclick;
$("help").onclick=()=>{
 if(page!=="predict" && !live)return originalHelp();
 openDialog("<h2>Đọc biểu đồ dự báo</h2><p>Chọn hai mô hình A và B. Di chuột trên đường biểu diễn hoặc dùng phím mũi tên để xem giá trị ở từng thời điểm. Mỗi mốc dự báo cho toàn bộ khoảng 1, 3 hoặc 5 phút kế tiếp.</p>"+
 "<p>Mô hình nhận 6 khoảng 10 giây liên tục. Số lượt đầu vào tính vào lúc xác nhận. Số lượt đối chiếu tính theo lúc qua vạch. Đường xanh lá chỉ xuất hiện khi đã đi hết khoảng dự báo.</p>"+
 "<p>Ensemble dùng trọng số chọn trên tập xác thực cho từng chỉ số và thời hạn. Trung bình 4 mô hình chia đều cho Moving Average, ARIMA, LightGBM và GRU. GRU + LightGBM chia đều cho 2 mô hình.</p>"+
 "<p>Chỉ dùng tập kiểm tra khi báo cáo kết quả. Sai số ở đây phụ thuộc vào camera và khoảng đang xem. Nút xuất CSV tải các điểm đang hiển thị. Tab Tổng quan vẫn dùng cách tính trung bình 60 giây.</p>"+
 (live?"<p>Chọn mốc cuối để theo dõi dữ liệu mới từ Spark và PostgreSQL. Phiên đã kết thúc chỉ cho phép phát lại.</p>":""));
};

const sourceBadge=document.querySelector(".source");
function waiting(message){
 $("fc-wait").hidden=!message;
 $("fc-wait-msg").textContent=message;
 document.querySelectorAll("#home,#predict,#cams,#log,.player,nav,.actions").forEach(x=>x.style.display=message?"none":"");
}
let etag="";
async function followStream(){
 try{
  const response=await fetch("/live",{cache:"no-store",headers:etag?{"If-None-Match":etag}:{}});
  if(response.status===304){
   sourceBadge.textContent=streamStatus(data);
   return;
  }
  if(!response.ok)throw Error(({404:"Đang chờ phiên GD6.2.",503:"Chưa kết nối được PostgreSQL. Hãy kiểm tra dịch vụ dữ liệu của dự án.",409:"Đang chờ đồng bộ dữ liệu camera."})[response.status]||"Chưa đọc được dữ liệu camera.");
  const next=await response.json(), reset=next.session!==data?.session || next.end<data.end;
  if(reset){
   stop();etag="";$("fc-camera").innerHTML="";last=-1;idx=0;page="predict";selected=next.cameras.length-1;
   $("dialog").close();
   document.querySelector(".heading .muted").textContent="Plaza 01 · "+next.cameras.length+" camera · Spark và PostgreSQL";
   document.querySelector(".breakdown h2").textContent="Chi tiết "+next.cameras.length+" vùng";
   document.querySelector(".end").textContent=time(next.ticks);
  }
  sourceBadge.textContent=streamStatus(next);
  const follow=last<0||idx===last;
  data=next;cams=data.cameras;events=data.events;
  last=cams[0].rows.length-1;
  if(last<0){
   waiting(next.phase==="done"?"Phiên đã kết thúc. Chưa có số liệu đối chiếu trong cơ sở dữ liệu.":"Chờ cửa sổ dữ liệu 10 giây đầu tiên.");
   return;
  }
  waiting("");
  if(reset || !$("fc-camera").options.length)forecastMenus();
  $("seek").max=last;
  idx=follow?last:Math.min(idx,last);
  show(page);
  etag=response.headers.get("ETag");
 }catch(e){
  sourceBadge.textContent=last<0?"Chờ kết nối":"Mất kết nối · Dữ liệu cũ";
  if(last<0)waiting(e instanceof TypeError?"Mất kết nối tới dashboard. Đang thử lại.":e.message);
  console.warn(e.message);
 }finally{
  setTimeout(followStream,data?.done||last<0||data?.phase==="failed"?3500:1200);
 }
}
function streamStatus(next){
 if(next.phase==="failed")return "Phiên bị gián đoạn";
 if(next.phase==="done")return "Phiên đã kết thúc";
 return "Đang nhận dữ liệu";
}
if(live){
 sourceBadge.textContent="Chờ kết nối";
 $("heading").textContent="Dự báo theo luồng camera";
 document.querySelector(".heading .muted").textContent="Plaza 01 · Spark và PostgreSQL";
 $("cameraInfo").insertAdjacentHTML("afterend",'<p class="muted" id="sql"></p>');
 document.querySelector("footer").textContent="Chọn mốc cuối để theo dõi cửa sổ mới. Dữ liệu cập nhật mỗi 10 giây, chờ thêm 2 giây xác nhận qua vạch.";
 waiting("Đang đọc dữ liệu camera…");
 followStream();
}else{
 $("sourceLink").href="/stream";
 $("sourceLink").textContent="Luồng trực tiếp";
 idx=Math.min(191,last);
 forecastMenus();stop();show("predict");
}
