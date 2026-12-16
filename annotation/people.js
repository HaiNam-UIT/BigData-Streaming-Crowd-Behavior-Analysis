"use strict";
const $ = id => document.getElementById(id);
const canvas = $("image"), ctx = canvas.getContext("2d");
const labels = {new:"Chưa làm", draft:"Bản nháp", flagged:"Cần xem lại", approved:"Đã duyệt", conflict:"Xung đột"};
const filters = ["camera", "split", "status"];
const W=1920, H=1080, clamp=(v,a,b)=>Math.min(b,Math.max(a,v));
let items=[], subset=[], selectedFilters=["","",""], row, doc, photo, boxes=[], metadata;
let busy=false, dirty=false, drawing=false, hidden=false, priority=false, space=false;
let undo=[], redo=[], sel=-1, drag=null, zoom=1, ox=0, oy=0, timer;

function notify(text,error=false){
  const m=$("message");
  m.textContent=text;
  m.className=error?"error":"";
  m.hidden=false;
  clearTimeout(timer);
  timer=setTimeout(()=>m.hidden=true,error?8000:2500);
}
async function fetchJSON(path,options){
  const response=await fetch("/api/items"+path,options);
  if(!response.ok){
    const body=await response.json().catch(()=>({}));
    throw Error(typeof body.detail==="string"?body.detail:"Không thể đọc hoặc lưu dữ liệu.");
  }
  return response.json();
}
function controls(){
  for(const el of document.querySelectorAll("button,select,textarea")){
    el.disabled=busy || (!photo && !filters.includes(el.id) && !["item","prev","next","skip"].includes(el.id));
  }
  const idx=subset.indexOf(row);
  $("prev").disabled=busy||idx<=0;
  $("next").disabled=busy||idx<0||idx>=subset.length-1;
  $("skip").disabled=busy||!subset.some(r=>r!==row && r.status!=="approved");
  $("del").disabled=busy||!photo||sel<0||hidden;
  $("undo").disabled=busy||!undo.length;
  $("redo").disabled=busy||!redo.length;
  $("note").disabled=busy||!photo;
  $("state").textContent=row?labels[row.status]:"";
  $("saved").textContent=dirty?"Chưa lưu":doc?.reviewer?"Đã lưu · "+doc.reviewer:"";
  $("pick").classList.toggle("active",!drawing);
  $("add").classList.toggle("active",drawing);
  $("hide").textContent=hidden?"Hiện hộp":"Ẩn hộp";
  $("priority").classList.toggle("active",priority);
  canvas.style.cursor=space?"grab":drawing?"crosshair":"default";
}
function refresh(){
  const n=items.filter(r=>r.status==="approved").length;
  $("total").textContent=n+" / "+items.length+" ảnh đã duyệt";
  $("bar").max=items.length;
  $("bar").value=n;
  subset=items.filter(r=>filters.every((f,i)=>!selectedFilters[i]||r[f]===selectedFilters[i]));
  $("item").replaceChildren(...subset.map((r,i)=>new Option(
    (i+1)+"/"+subset.length+" · "+r.camera+" · "+(r.frame/10).toFixed(1)+" s · "+r.split+" · "+labels[r.status],r.key)));
  if(!subset.length)$("item").add(new Option("Không có ảnh phù hợp",""));
}
function leave(){
  if(!busy&&!drag&&(!dirty||confirm("Bỏ các thay đổi chưa lưu của ảnh hiện tại?")))return true;
  filters.forEach((f,i)=>$(f).value=selectedFilters[i]);
  $("item").value=row?.key||"";
  return false;
}
async function openRow(r){
  busy=true;
  row=r; photo=null; doc=null; boxes=[]; dirty=false; sel=-1; undo=[]; redo=[];
  drawing=false; hidden=false; priority=false; drag=null;
  $("note").value="";
  $("item").value=r?.key||"";
  $("filename").textContent=r?r.key+" · "+r.split:"Không còn ảnh phù hợp. Hãy đổi bộ lọc.";
  renderList(); controls(); fit();
  try{
    if(!r)return;
    const img=new Image();
    img.src="/api/image/"+r.key;
    const [data]=await Promise.all([fetchJSON("/"+r.key),img.decode()]);
    if(img.naturalWidth!==W||img.naturalHeight!==H)throw Error("Sai kích thước ảnh.");
    doc=data; photo=img; boxes=doc.boxes.slice();
    row.status=doc.status;
    metadata=new Map(doc.ai.map(b=>[b.xyxy.join(),b]));
    $("note").value=doc.note;
    renderList(); fit();
  }catch(err){notify(err.message,true)}
  finally{busy=false;controls()}
}
function move(step,skip=false){
  if(!leave())return;
  let i=subset.indexOf(row);
  if(skip){
    for(let t=1;t<subset.length;t++){
      const r=subset[(i+t)%subset.length];
      if(r.status!=="approved")return openRow(r);
    }
  }else if(subset[i+step])openRow(subset[i+step]);
}
async function save(status){
  if(!photo||busy||drag)return;
  const reviewer=$("name").value.trim();
  if(status==="approved"&&!reviewer){notify("Hãy nhập tên người duyệt.",true);$("name").focus();return}
  if(doc.status==="approved"&&status!=="approved"&&!confirm("Rút nhãn đã duyệt khỏi thư mục labels và lưu bản sửa để rà lại?"))return;
  busy=true;controls();
  try{
    const i=subset.indexOf(row);
    const saved=await fetchJSON("/"+row.key,{method:"POST",
      headers:{"Content-Type":"application/json","X-Plaza":"review"},
      body:JSON.stringify({boxes,status,reviewer,note:$("note").value,revision:doc.revision})});
    doc={...saved,ai:doc.ai};
    dirty=false;row.status=status;row.count=boxes.length;
    refresh();
    notify("Đã lưu · "+row.camera+" · "+boxes.length+" hộp · "+labels[status]);
    const kept=subset.includes(row);
    if(kept)$("item").value=row.key;
    if(status==="approved"||!kept){
      const j=kept?subset.indexOf(row)+1:i;
      const next=subset.slice(j).concat(subset.slice(0,j)).find(r=>r!==row&&r.status!=="approved");
      if(next||!kept)await openRow(next||subset[i]||subset[0]);
      else notify("Đã duyệt hết ảnh trong bộ lọc này.");
    }
  }catch(err){notify(err.message,true)}
  finally{busy=false;controls()}
}
function meta(b){return metadata.get(b.join())}
function renderList(){
  $("count").textContent=boxes.length+" hộp người";
  $("priority").textContent="Ưu tiên ("+boxes.filter(b=>meta(b)?.check).length+")";
  const nodes=[];
  boxes.forEach((b,i)=>{
    const m=meta(b);
    if(priority&&!m?.check)return;
    const el=document.createElement("button");
    el.id="box"+i;
    el.className=!m?"manual":m.check?"check":"";
    el.classList.toggle("active",sel===i);
    const fields=["● "+(i+1),!m?"Đã chỉnh":m.model==="both"?"2 mô hình":m.model.toUpperCase(),m?Math.round(m.score*100)+"%":"—"];
    fields.forEach((s,k)=>{
      const part=document.createElement(k?"span":"b");
      part.textContent=s;
      el.append(part);
    });
    el.onclick=()=>select(i);
    el.ondblclick=()=>focusBox(i);
    nodes.push(el);
  });
  $("list").replaceChildren(...nodes);
}
function select(i){
  if(sel!==i)$("box"+sel)?.classList.remove("active");
  sel=i;
  const el=$("box"+sel);
  el?.classList.add("active");
  if(el){
    const list=$("list"),p=el.getBoundingClientRect(),v=list.getBoundingClientRect();
    if(p.top<v.top||p.bottom>v.bottom)list.scrollTop+=p.top-v.top-40;
  }
  hidden=false;drawing=false;
  controls();paint();
}
function changed(){
  dirty=true;priority=false;hidden=false;drawing=false;
  renderList();select(sel);
}
function edit(next,index){
  undo.push({boxes,sel});
  redo=[];boxes=next;sel=index;changed();
}
function restore(from,to){
  if(!from.length||busy||drag)return;
  to.push({boxes,sel});
  ({boxes,sel}=from.pop());changed();
}
function remove(){
  if(sel>=0&&!hidden&&!busy&&!drag)edit(boxes.filter((_,i)=>i!==sel),-1);
}

// Screen positions are in CSS pixels. Box coordinates stay in original image pixels.
const scale=()=>canvas.clientWidth/W*zoom;
const point=e=>{
  const r=canvas.getBoundingClientRect();
  return [clamp((e.clientX-r.left-ox)/scale(),0,W),clamp((e.clientY-r.top-oy)/scale(),0,H)];
};
function fit(){zoom=1;ox=oy=0;paint()}
function zoomAt(factor,x=canvas.clientWidth/2,y=canvas.clientHeight/2){
  if(!photo||drag)return;
  const next=clamp(zoom*factor,1,18);
  ox=x-(x-ox)*next/zoom;oy=y-(y-oy)*next/zoom;
  zoom=next;paint();
}
function focusBox(i){
  if(i<0)return;
  select(i);
  const [a,b,c,d]=boxes[i];
  zoom=clamp(.62*Math.min(W/(c-a),H/(d-b)),1,18);
  ox=canvas.clientWidth/2-scale()*(a+c)/2;oy=canvas.clientHeight/2-scale()*(b+d)/2;
  paint();
}
const handles=([a,b,c,d])=>[[a,b,"lt"],[(a+c)/2,b,"t"],[c,b,"rt"],[c,(b+d)/2,"r"],
  [c,d,"rb"],[(a+c)/2,d,"b"],[a,d,"lb"],[a,(b+d)/2,"l"]];
function paint(){
  const w=canvas.clientWidth,h=canvas.clientHeight,ratio=window.devicePixelRatio||1;
  if(!w||!h)return;
  if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){
    canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
  }
  ctx.setTransform(ratio,0,0,ratio,0,0);
  ctx.clearRect(0,0,w,h);
  $("fit").textContent=Math.round(zoom*100)+"%";
  if(!photo)return;
  ox=clamp(ox,w*(1-zoom),0);oy=clamp(oy,h*(1-zoom),0);
  ctx.drawImage(photo,ox,oy,w*zoom,h*zoom);
  if(hidden)return;
  const s=scale();
  function rect([x,y,u,v],color,active){
    ctx.lineWidth=active?2:1.5;
    ctx.strokeStyle=color;
    ctx.strokeRect(x*s+ox,y*s+oy,(u-x)*s,(v-y)*s);
  }
  boxes.forEach((b,i)=>{
    if(i===sel)return;
    const m=meta(b);
    rect(b,!m?"#75afff":m.check?"#ffb530":"#38f5cd",false);
  });
  if(sel>=0&&!drawing){
    const b=boxes[sel];
    ctx.fillStyle="#fff2";
    ctx.fillRect(b[0]*s+ox,b[1]*s+oy,(b[2]-b[0])*s,(b[3]-b[1])*s);
    rect(b,"white",true);
    for(const [x,y] of handles(b)){
      ctx.fillStyle="#122338";ctx.fillRect(x*s+ox-4,y*s+oy-4,8,8);
      ctx.fillStyle="white";ctx.fillRect(x*s+ox-3,y*s+oy-3,6,6);
    }
  }
  if(drag?.preview)rect(drag.preview,"#75afff",true);
}
function hit(x,y){
  // Keep a box picked from the sidebar draggable even in a dense crowd.
  if(sel>=0){
    const [a,b,c,d]=boxes[sel];
    if(a<=x&&x<=c&&b<=y&&y<=d)return sel;
  }
  let index=-1,area=Infinity;
  boxes.forEach(([a,b,c,d],i)=>{
    if(a<=x&&x<=c&&b<=y&&y<=d&&(c-a)*(d-b)<area){
      area=(c-a)*(d-b);index=i;
    }
  });
  return index;
}
function handleAt(x,y){
  if(sel<0)return;
  return handles(boxes[sel]).find(([u,v])=>Math.max(Math.abs(u-x),Math.abs(v-y))*scale()<6)?.[2];
}
canvas.onpointerdown=e=>{
  if(busy||!photo||drag||e.button>1)return;
  const [x,y]=point(e);
  const start={x,y,id:e.pointerId,px:e.clientX,py:e.clientY,ox,oy};
  canvas.setPointerCapture(e.pointerId);
  if(space||e.button===1)drag={...start,mode:"pan"};
  else if(hidden)return;
  else if(drawing)drag={...start,mode:"draw"};
  else{
    const handle=handleAt(x,y);
    if(!handle)select(hit(x,y));
    if(sel>=0)drag={...start,mode:"edit",handle,original:boxes};
  }
};
canvas.onpointermove=e=>{
  const [x,y]=point(e);
  if(!drag){
    const handle=handleAt(x,y);
    canvas.style.cursor=space?"grab":drawing?"crosshair":hidden?"default":
      handle?({lt:"nwse",rb:"nwse",rt:"nesw",lb:"nesw",t:"ns",b:"ns",l:"ew",r:"ew"}[handle]+"-resize"):
      hit(x,y)>=0?"move":"default";
    return;
  }
  const g=drag;
  if(e.pointerId!==g.id)return;
  if(g.mode==="pan"){ox=g.ox+e.clientX-g.px;oy=g.oy+e.clientY-g.py}
  if(g.mode==="draw")g.preview=[Math.min(g.x,x),Math.min(g.y,y),Math.max(g.x,x),Math.max(g.y,y)];
  if(g.mode==="edit"){
    let [a,b,c,d]=g.original[sel];
    const h=g.handle;
    if(!h){
      const dx=clamp(x-g.x,-a,W-c),dy=clamp(y-g.y,-b,H-d);
      a+=dx;c+=dx;b+=dy;d+=dy;
    }else{
      if(h.includes("l"))a=clamp(x,0,c-2);
      if(h.includes("r"))c=clamp(x,a+2,W);
      if(h.includes("t"))b=clamp(y,0,d-2);
      if(h.includes("b"))d=clamp(y,b+2,H);
    }
    boxes=g.original.slice();boxes[sel]=[a,b,c,d].map(n=>Math.round(n*100)/100);
  }
  paint();
};
function cancelDrag(){
  if(drag?.original)boxes=drag.original;
  drag=null;paint();
}
canvas.onpointercancel=canvas.onlostpointercapture=cancelDrag;
canvas.onpointerup=e=>{
  if(!drag||drag.id!==e.pointerId)return;
  const g=drag;
  drag=null;
  if(g.preview){
    const [a,b,c,d]=g.preview;
    if(c-a>=2&&d-b>=2)edit([...boxes,g.preview.map(v=>Math.round(v*100)/100)],boxes.length);
  }
  if(g.original&&boxes[sel].join()!==g.original[sel].join()){
    const next=boxes;
    boxes=g.original;edit(next,sel);
  }
  paint();
};
canvas.ondblclick=()=>{if(!hidden&&sel>=0)focusBox(sel)};
canvas.onwheel=e=>{
  e.preventDefault();
  zoomAt(e.deltaY<0?1.22:1/1.22,e.offsetX,e.offsetY);
};
new ResizeObserver(paint).observe(canvas);

$("pick").onclick=()=>select(-1);
$("add").onclick=()=>{select(-1);drawing=true;controls()};
$("del").onclick=remove;
$("undo").onclick=()=>restore(undo,redo);
$("redo").onclick=()=>restore(redo,undo);
$("reset").onclick=()=>{if(confirm("Quay về gợi ý AI lần đầu? Bản đang sửa, kể cả các chỉnh sửa AI lần 2, sẽ được thay thế. Bạn có thể hoàn tác bằng Ctrl+Z."))edit(doc.ai.map(b=>b.xyxy),-1)};
$("hide").onclick=()=>{hidden=!hidden;drawing=false;controls();paint()};
$("fit").onclick=fit;
$("plus").onclick=()=>zoomAt(1.4);
$("minus").onclick=()=>zoomAt(1/1.4);
$("priority").onclick=()=>{priority=!priority;renderList();controls()};
$("note").oninput=()=>{dirty=true;controls()};
$("name").value=localStorage.getItem("plazaReviewer")||"";
$("name").oninput=()=>localStorage.setItem("plazaReviewer",$("name").value);
$("prev").onclick=()=>move(-1);
$("next").onclick=()=>move(1);
$("skip").onclick=()=>move(1,true);
$("item").onchange=()=>{if(leave())openRow(subset.find(r=>r.key===$("item").value))};
for(const f of filters)$(f).onchange=()=>{
  if(!leave())return;
  selectedFilters=filters.map(k=>$(k).value);
  refresh();openRow(subset[0]);
};
for(const status of ["draft","flagged","approved"])$(status).onclick=()=>save(status);
window.onbeforeunload=e=>{if(dirty||drag){e.preventDefault();e.returnValue=""}};
window.onblur=()=>{space=false;cancelDrag()};
window.onkeyup=e=>{if(e.code==="Space"){space=false;controls()}};
window.onkeydown=e=>{
  if(busy)return;
  const key=e.key.toLowerCase(), ctrl=e.ctrlKey||e.metaKey;
  if(ctrl&&key==="s"){e.preventDefault();if(!drag)save("draft");return}
  if(e.target.matches("input,textarea,select"))return;
  if(key==="escape"){cancelDrag();select(-1);return}
  if(drag)return;
  if(e.code==="Space"){e.preventDefault();space=true;controls();return}
  if(ctrl&&["y","z"].includes(key)){
    e.preventDefault();$(key==="y"||e.shiftKey?"redo":"undo").click();return;
  }
  const action={b:"add",v:"pick",delete:"del",h:"hide","0":"fit",a:"prev",d:"next"}[key];
  if(action&&!ctrl&&!e.altKey){e.preventDefault();$(action).click()}
};
async function init(){
  busy=true;controls();
  try{
    items=await fetchJSON("");
    for(const c of new Set(items.map(r=>r.camera)))$("camera").add(new Option(c,c));
    for(const [s,title] of Object.entries(labels))$("status").add(new Option(title,s));
    refresh();
    await openRow(items.find(r=>r.status!=="approved")||items[0]);
  }catch(err){notify(err.message,true)}
}
init();
