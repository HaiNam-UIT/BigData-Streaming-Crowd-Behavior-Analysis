'use strict';
const $ = id => document.getElementById(id);
const v=$('movie'), ctx=$('overlay').getContext('2d');
let review=null;
const modes=['forecast','alerts'], flags=['density_spike','gathering','counterflow'];
const names=['Tăng mật độ','Tụ tập','Ngược dòng'];
const choices=[['yes','Có'],['no','Không'],['uncertain','Chưa rõ']];
const clone=x=>structuredClone(x);
const pad=x=>String(x).padStart(2,'0');
const clock=t=>pad(Math.floor(t/600))+':'+pad(Math.floor(t/10)%60);
const num=x=>x.toLocaleString('vi-VN',{maximumFractionDigits:4});
const label=(id,t)=>$(id).textContent=t;
let cfg,cameras=[],actor='',rev=0,rows={},mode=modes[0],cam='CAM01',idx=0,row={},undo=[];
let seq=0, queue=[],busy=false,blocked=false,conflict=false,completing=false;
let current=0,lower=0,ready=false,frameCb=null,shown=true,ruler=false,ring=null,center=null,measureSeq=0;
const masks={};
const first=(m=mode)=>m==='alerts'?25:0;
const key=(m=mode,c=cam,i=idx)=>[m,c,i].join('/');
const win=()=>cfg[cam].windows[idx];
const blank=()=>mode==='forecast'?{steps:{},hits:[],notes:'',done:false}:
 {density_spike:'',gathering:'',counterflow:'',notes:'',done:false};
const validPosition=t=>t>=0 && t<=99;
const items=()=>modes.flatMap(m=>cameras.flatMap(c=>Array.from({length:60-first(m)},(_,i)=>key(m,c,first(m)+i))));
function button(text,fn,title=''){
  const b=document.createElement('button'); b.type='button'; b.textContent=text; b.onclick=fn;
  if(title)b.title=title;
  return b;
}
function say(t=''){label('message',t)}
function sync(t,warn=false){ label('sync',t); $('sync').classList.toggle('warn',warn); }
function saved(){sync(actor?'Đã lưu trên máy':'Chưa chọn người ghi')}
function storage(k,value){
  try{if(value===undefined)return localStorage.getItem(k); localStorage.setItem(k,value)}catch{}
}
async function api(path,payload){
  const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},
     body:JSON.stringify(payload),signal:AbortSignal.timeout(10000)});
  const model=await res.json();
  if(!res.ok)throw Object.assign(new Error(model.error||'Lỗi ghi dữ liệu.'),{status:res.status});
  return model;
}
function persist(finish=false){
  row.done=finish; row.recheck=false;
  const k=key();
  rows[k]=clone(row);
  queue.push({key:k,row:clone(row),nonce:crypto.randomUUID(),finish});
  if(finish){completing=true; $('done').disabled=true}
  showProgress();
  pump();
}
async function pump(){
  if(busy||blocked||queue.length===0)return;
  busy=true; sync('Đang lưu…');
  while(queue.length){
    let job=queue[0];
    try{
      const result=await api('save',{name:actor,rev,key:job.key,row:job.row,nonce:job.nonce});
      rev=result.rev; queue.shift();
      for(const [k,d] of Object.entries(result.changed)){
        if(!queue.some(j=>j.key===k)){
          rows[k]=d;
          if(k===key())row=clone(d);
        }
      }
      if(job.finish){
        completing=false;
        if(job.key===key()){
          const pending=Object.values(result.changed).filter(r=>r.recheck).length;
          advance();
          if(pending)say('Đã thay đổi dữ liệu đối chiếu. Cần xem lại '+pending+' đoạn Task 34.');
        }
      }
      showProgress();
      if(mode==='alerts')assist();
    }catch(e){
      blocked=true;conflict=e.status===409;
      sync(conflict?'Có thay đổi ở cửa sổ khác':'Chưa lưu • giữ trang này',true);
      $('retry').hidden=conflict;
      say((e.status?e.message:'Mất kết nối. Mở lại máy chủ rồi bấm Thử lưu lại.')+' Chưa ghi đè dữ liệu.');
      break;
    }
  }
  busy=false;
  if(!blocked)saved();
}
$('retry').onclick=()=>{blocked=false;$('retry').hidden=true;say();pump()};
window.addEventListener('beforeunload',e=>{if(queue.length){e.preventDefault(); e.returnValue=''}});
function canLeave(){
  if(busy||queue.length||blocked||completing){
    if(!blocked)say('Đang ghi bản nháp, vui lòng chờ một chút.');
    return false;
  }
  return true;
}
function changed(edit,history=true){
  if(!actor||blocked||completing)return;
  const prev=clone(row);
  edit();
  if(JSON.stringify(row)===JSON.stringify(prev))return;
  if(history){undo.push(prev); if(undo.length>120)undo.shift()}
  say();persist();renderRow();
}
function undoLast(){
  if(!undo.length||blocked||completing)return;
  v.pause();const notes=row.notes;row=undo.pop();row.notes=notes;persist();renderRow();
}
$('undo').onclick=undoLast;
function cursorKey(){return location.pathname+'last:'+actor.toLocaleLowerCase('vi')}
function gotoKey(k){const [m,c,i]=k.split('/');select(m,c,Number(i))}

function ids(m,c){
 return cfg[c].windows.map((w,i)=>i).filter(i=>m==='forecast'||(i>=25&&(!review||review[key(m,c,i)]||rows[key(m,c,i)]?.done===false)));
}
function order(){
 return cameras.flatMap(c=>ids('alerts',c).map(i=>key('alerts',c,i))).concat(cameras.flatMap(c=>ids('forecast',c).map(i=>key('forecast',c,i))));
}
function jump(){
 const keys=review?order():cameras.flatMap(c=>modes.flatMap(m=>ids(m,c).map(i=>key(m,c,i)))),p=keys.indexOf(key());
 const target=keys.slice(p+1).concat(keys.slice(0,p+1)).find(k=>!rows[k]?.done);
 if(!target){say('Đã xác nhận đủ. Xuất 14 CSV để lưu kết quả rà soát.');return}
 gotoKey(target);
}
function advance(){
 if(!review){if(idx<59)select(mode,cam,idx+1);else jump();return}
 if(mode==='forecast'){
   const go=ids('alerts',cam).find(t=>t>=idx&&t<=idx+6&&!rows[key('alerts',cam,t)]?.done);
   if(go!==undefined){select('alerts',cam,go);return}
 }
 jump();
}
function select(m,c,i){
  if(i<first(m)||i>=60||!cfg[c])return;
  const list=ids(m,c);
  if(!list.includes(i))i=list.find(n=>!rows[key(m,c,n)]?.done)??list[0];
  if(i===undefined){say('Camera này không có mục cần rà.');return}
  const pos=list.indexOf(i);
  const swap=cam!==c||!v.hasAttribute('src');
  const changedMode=mode!==m;
  v.pause(); cancelFrames();seq++;
  mode=m;cam=c;idx=i;
  row=clone(rows[key()]||blank());undo=[];say();
  if(actor)storage(cursorKey(),key());
  $('countForm').hidden=mode!=='forecast';$('alertForm').hidden=mode!=='alerts';
  $('notes').placeholder=mode==='forecast'?'Ghi lý do nếu khó quan sát…':'Mốc bắt đầu – kết thúc và lý do…';
  $('slot').replaceChildren();
  for(const n of list)$('slot').add(new Option('',n));
  $('slot').value=i;
  $('prev').disabled=pos===0;$('next').disabled=pos===list.length-1;
  label('index',(mode==='alerts'?'RÀ SOÁT ':'ĐOẠN ')+pad(pos+1)+' / '+list.length);
  $('reason').hidden=!review;
  const prior=review?.[key()];
  const desc=prior?Object.keys(prior).map(f=>names[flags.indexOf(f)]+' (gốc '+(prior[f]==='yes'?'Có':'Không')+')').join(' · '):'Số đếm đã thay đổi, kiểm tra lại ba mục';
  label('reason',mode==='alerts'?desc+'. Xem video, ghi lý do và xác nhận. Có thể sửa số đếm cùng mốc ở Task 33.':'Bản sao Task 33 · Chỉ sửa khi kiểm tra thấy lệch. Đổi số đếm có thể làm phát sinh đoạn cần xem lại.');
  for(let f of flags)$(f+'Info').closest('.question').dataset.check=prior&&prior[f]?'yes':'no';
  label('stamp',clock(win().start_tick)+' – '+clock(win().stop_tick));
  label('camera',cam);label('src',cfg[cam].video+' · 10 FPS');
  label('zone',cfg[cam].zone+' · '+num(cfg[cam].area)+' m²');
  if(swap||changedMode){setRuler(false);shown=true;label('mask','Ẩn viền')}
  if(mode==='alerts')label('wideInfo','Task 34 · '+clock(win().start_tick)+' – '+clock(win().stop_tick));
  source(swap);renderRow();showProgress();
}
function navigate(m,c,i){
  if(!canLeave()){$('slot').value=idx;return}
  select(m,c,i);
}
function showProgress(){
  const completed=Object.keys(rows).filter(k=>rows[k].done);
  let fc=completed.filter(k=>k.startsWith('forecast/')).length;
  label('n33',fc+'/420');label('n34',(completed.length-fc)+'/245');
  const audit=review?Object.keys(review):items();
  const done=audit.filter(k=>rows[k]?.done).length;
  const other=Object.keys(rows).filter(k=>review&&!review[k]&&!rows[k].done).length;
  label('total',done+' / '+audit.length+(review?' đã rà':' đoạn')+(other?' · '+other+' đoạn phát sinh':'')); $('progress').max=audit.length;$('progress').value=done;
  for(let m of modes)$(m).classList.toggle('active',mode===m);
  for(let c of cameras){
    const list=ids(mode,c),cnt=list.filter(i=>rows[key(mode,c,i)]?.done).length;
    const b=$('btn'+c);b.classList.toggle('on',c===cam);
    b.disabled=!list.length;
    b.querySelector('span').textContent=cnt+'/'+list.length;
    b.querySelector('i').style.width=(cnt*100/list.length)+'%';
  }
  for(const o of $('slot').options){
    const k=key(mode,cam,+o.value), r=rows[k];
    o.textContent=(r?.done?'✓ ':r?.recheck?'! ':r?'• ':'')+clock(cfg[cam].windows[+o.value].start_tick);
  }
  label('status',row.done?'✓ Đã xác nhận':row.recheck?'Dữ liệu đã đổi · Xem lại':rows[key()]?'Bản nháp':'Chưa ghi');
  $('status').classList.toggle('ok',!!row.done);
  $('undo').disabled=!undo.length;
  $('done').disabled=completing||!actor||blocked||!ready||current<0;
}
for(const m of modes)$(m).onclick=()=>{
  if(m===mode)return;
  let i=m==='alerts'?Math.max(25,idx):idx;
  if(m==='alerts'&&!ids(m,cam).length){const go=order().find(k=>k.startsWith('alerts/'));if(go&&canLeave())gotoKey(go);return}
  if(m==='alerts'&&!ids(m,cam).includes(i))i=ids(m,cam).find(t=>!rows[key(m,cam,t)]?.done)??ids(m,cam)[0];
  navigate(m,cam,i);
};
$('jump').onclick=()=>{if(canLeave())jump()};
$('slot').onchange=()=>navigate(mode,cam,+$('slot').value);
$('prev').onclick=()=>navigate(mode,cam,ids(mode,cam)[$('slot').selectedIndex-1]);
$('next').onclick=()=>navigate(mode,cam,ids(mode,cam)[$('slot').selectedIndex+1]);
$('done').onclick=()=>{
  if(!actor||!ready||completing||blocked)return;
  v.pause();
  if(current<0)return say('Bạn đang xem lại phút trước. Bấm Về đầu để trở lại đoạn cần ghi.');
  if(mode==='forecast'&&row.steps[0]===undefined){say('Nhập số người đầu đoạn. Nếu vắng, nhập 0.');$('initial').focus();return}
  if(mode==='alerts'&&flags.some(f=>!row[f]))return say('Chọn đủ ba mục. Chọn Chưa rõ khi thiếu căn cứ.');
  say();persist(true);
};
$('notes').oninput=e=>changed(()=>{row.notes=e.target.value},false);

function draw(){
  ctx.clearRect(0,0,960,540);if(!cfg)return;
  let c=cfg[cam],mask=masks[cam];
  if(shown&&mask){
    ctx.drawImage(mask,0,0);
    const {x1,y1,x2,y2,inside_side}=c.line;
    let a=Math.atan2(y2-y1,x2-x1)+(inside_side==='positive'?1:-1)*Math.PI/2;
    let x=(x1+x2)/2,y=(y1+y2)/2;
    ctx.save();ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);
    ctx.moveTo(x,y); x+=34*Math.cos(a); y+=34*Math.sin(a); ctx.lineTo(x,y);
    for(let b of [a-.5,a+.5]){ctx.moveTo(x,y);ctx.lineTo(x-11*Math.cos(b),y-11*Math.sin(b))}
    ctx.lineWidth=4;ctx.strokeStyle='#101d2666';ctx.stroke();
    ctx.lineWidth=2.3;ctx.strokeStyle='#ffde22';ctx.stroke();ctx.restore();
  }
  if(ring&&center&&ruler){
    ctx.save();ctx.strokeStyle='white';ctx.lineWidth=2;
    ctx.beginPath();ctx.arc(center[0],center[1],4,0,Math.PI*2);ctx.stroke();
    ctx.beginPath();let started=false;
    for(let xy of ring){if(!xy){started=false;continue}if(started)ctx.lineTo(...xy);else ctx.moveTo(...xy);started=true}
    ctx.lineWidth=4;ctx.strokeStyle='#3d246d';ctx.stroke();ctx.setLineDash([7,3]);ctx.lineWidth=2.5;ctx.strokeStyle='#f4cdff';ctx.stroke();
    ctx.restore();
  }
}
async function makeMask(c){
  const img=new Image();img.src='data:image/png;base64,'+cfg[c].mask;await img.decode();
  const buf=document.createElement('canvas');buf.width=960;buf.height=540;
  const g=buf.getContext('2d');g.drawImage(img,0,0);
  const pixels=g.getImageData(0,0,960,540),d=pixels.data;
  for(let i=0;i<d.length;i+=4){
    const on=d[i];d[i]=0;d[i+1]=255;d[i+2]=155;d[i+3]=on?255:0;
  }
  g.putImageData(pixels,0,0);masks[c]=buf;
}
function setRuler(state){
  ruler=state;measureSeq++;ring=null;center=null;
  $('screen').classList.toggle('crosshair',ruler);
  $('measure').classList.toggle('active',ruler);
  label('measure',state?'Bỏ thước':'Đo bán kính 1,5 m');
  label('rulerHint',state?'Nhấp tại tâm nhóm trên mặt đất':'Theo hiệu chuẩn Plaza');
  draw();
}
$('measure').onclick=()=>setRuler(!ruler);
$('screen').onclick=async e=>{
  if(!ruler){toggle();return}
  v.pause(); const r=$('overlay').getBoundingClientRect(),id=++measureSeq;
  const x=(e.clientX-r.left)*960/r.width,y=(e.clientY-r.top)*540/r.height;
  try{
    const answer=await api('circle',{cam,x,y});
    if(id!==measureSeq)return;
    ring=answer.ring;center=[x,y];draw();say();
  }catch(err){if(id===measureSeq){ring=null;center=null;draw();say(err.message)}}
};
$('mask').onclick=()=>{shown=!shown;draw();label('mask',shown?'Ẩn viền':'Hiện viền')};
$('expand').onclick=()=>{const large=$('viewer').classList.toggle('large');label('expand',large?'⛶  Thu nhỏ':'⛶  Phóng to')};
function cancelFrames(){
  if(frameCb!==null){v.cancelVideoFrameCallback(frameCb);frameCb=null}
}
function source(swap){
  lower=0;current=0;ready=false;$('bar').min=0;$('bar').value=0;
  label('history','↶ 60 giây trước');draw();updateFrame(0);
  $('loading').hidden=false;label('loading','Đang mở '+cfg[cam].video+'…');
  if(swap){v.src='video/'+cam;v.load()}
  else if(v.readyState>=1)seek(0);
}
v.onloadedmetadata=()=>seek(0);
v.onerror=()=>{ready=false;$('loading').hidden=false;label('loading','Không mở được '+cfg[cam].video+'. Kiểm tra máy chủ rồi tải lại.');showProgress()};
function updateFrame(t){
  current=Math.min(99,Math.max(lower,t));
  $('bar').value=current;
  const tick=win().start_tick+current;
  label('time',clock(tick)+'.'+tick%10);
  label('frame',(current<0?'Xem trước · ':'')+'Khung '+current+' / 99   ·   Nguồn '+(win().start_frame+current));
  $('done').disabled=current<0||completing||!actor||blocked||!ready;
  if(mode==='forecast'&&row.steps)renderPeople();
}
function seek(n){
  v.pause();cancelFrames();
  n=Math.min(99,Math.max(lower,n));
  if(v.readyState<1)return;
  updateFrame(n);
  const target=(win().start_frame+n+.25)/10;
  v.currentTime=target;
}
v.onseeked=()=>{
  if(v.seeking||Math.floor(v.currentTime*10)!==win().start_frame+current)return;
  ready=true;$('loading').hidden=true;showProgress();
};
function watch(){
  if(v.paused||frameCb!==null)return;
  const stamp=seq;
  frameCb=v.requestVideoFrameCallback((_,meta)=>{
    frameCb=null;
    if(stamp!==seq||v.paused)return;
    let rel=Math.round(meta.mediaTime*10)-win().start_frame;
    if(rel>=99){seek(99);return}
    if(rel>=lower)updateFrame(rel);
    watch();
  });
}
v.onplay=()=>{label('play','Ⅱ  Dừng');watch()};
v.onpause=()=>{label('play','▶  Phát');cancelFrames()};
async function toggle(){
  if(!ready)return;
  if(!v.paused){seek(current);return}
  if(current===99)seek(0);
  v.playbackRate=+$('rate').value;
  try{await v.play()}catch(e){if(e.name!=='AbortError')say('Vui lòng bấm Phát lại.')}
}
$('play').onclick=toggle;
$('rate').onchange=()=>v.playbackRate=+$('rate').value;
$('back').onclick=()=>seek(current-1);$('forward').onclick=()=>seek(current+1);
$('bar').oninput=()=>seek(+$('bar').value);
$('history').onclick=()=>{
  lower=lower<0?0:-600;$('bar').min=lower;
  label('history',lower<0?'Trở về đoạn':'↶ 60 giây trước');seek(lower);markers();
};
$('reset').onclick=()=>{lower=0;$('bar').min=0;label('history','↶ 60 giây trước');seek(0);markers()};
function people(t){
  let n=null;
  for(const [frame,value] of Object.entries(row.steps)){
    if(+frame>t)break; n=value;
  }
  return n;
}
function renderPeople(){
  const n=people(current);
  const countF=row.hits.filter(h=>h[1]==='F').length;
  label('wideInfo',current<0?'Đang xem lịch sử':'Trong vùng '+(n??'—')+'   ·   Thuận '+countF+'   ·   Ngược '+(row.hits.length-countF));
  label('people',n??'–');label('peopleAt',current<0?'đang xem lại':'người · khung '+current);
  const lock=current<0||completing;
  for(const id of ['F','R','plus','minus','initial'])$(id).disabled=lock;
  $('minus').disabled=lock||n===null||n===0;
  for(const q of $('steps').children)q.classList.toggle('current',+q.dataset.t===current);
}
function countAt(t,n){
  if(!validPosition(t)||mode!=='forecast'||!ready||current<0||completing)return;
  if(t!==0&&row.steps[0]===undefined){say('Nhập số người ở khung 0 trước.');$('initial').focus();return}
  if(!Number.isInteger(n)||n<0||n>999)return;
  if(!v.paused)seek(current);
  changed(()=>{row.steps[t]=n});
}
function delta(d){
  let n=people(current);
  if(n===null&&current===0)n=0;
  if(n===null){say('Nhập số người đầu đoạn trước.');return}
  countAt(current,n+d);
}
$('initial').oninput=e=>{
  if(e.target.value==='')return;
  countAt(0,Number(e.target.value));
};
$('initial').onblur=()=>{if(mode==='forecast')$('initial').value=row.steps[0]??''};
$('initial').onfocus=()=>{$('initial').select()};
$('plus').onclick=()=>delta(1);$('minus').onclick=()=>delta(-1);
function addHit(direction){
  if(!ready||current<0||mode!=='forecast')return;
  const n=current;
  if(!v.paused)seek(n);
  changed(()=>row.hits.push([n,direction]));
}
function dropHit(j){changed(()=>row.hits.splice(j,1))}
for(const dir of ['F','R']){
  $(dir).onclick=()=>addHit(dir);
  $('less'+dir).onclick=()=>{
    const j=row.hits.findLastIndex(h=>h[1]===dir);
    if(j>=0)dropHit(j);
  };
}
function chip(t,txt,remove){
  const span=document.createElement('span');span.className='chip';span.dataset.t=t;
  span.append(button(txt,()=>seek(t),'Đến khung '+t));
  if(remove)span.append(button('×',remove,'Bỏ mốc '+txt));
  return span;
}
function markers(){
  const layer=$('markers');layer.replaceChildren();
  function mark(n,style){
    const tag=document.createElement('i');tag.className=style;
    tag.style.left=((n-lower)/(99-lower)*100)+'%';layer.append(tag);
  }
  if(lower<0)mark(0,'');
  if(mode==='forecast'){
    Object.keys(row.steps).forEach(t=>mark(+t,''));
    row.hits.forEach(([n])=>mark(n,'hit'));
  }
}
function renderCount(){
  if(document.activeElement!==$('initial'))$('initial').value=row.steps[0]??'';
  const steps=Object.entries(row.steps);
  let sum=0;
  $('steps').replaceChildren();
  if(!steps.length)label('steps','Nhập 0 nếu vùng trống ở khung đầu.');
  steps.forEach(([t,n],j)=>{
    sum+=n*((steps[j+1]?.[0]??100)-t);
    $('steps').append(chip(+t,t+':'+n,+t===0?null:()=>changed(()=>delete row.steps[t])));
  });
  label('mean',steps.length?'TB '+num(sum/100)+' người':'TB —');
  $('hits').replaceChildren();
  for(let [j,[n,dir]] of row.hits.entries())$('hits').append(chip(n,dir+' · '+n,()=>dropHit(j)));
  if(!row.hits.length)label('hits','Ghi 1 lượt mỗi lần bấm. Không có lượt thì giữ 0.');
  for(const dir of ['F','R']){
    const n=row.hits.filter(h=>h[1]===dir).length;
    label(dir.toLowerCase()+'c',n);$('less'+dir).disabled=n===0;
  }
  if(row.hits.length)$('hits').scrollTop=$('hits').scrollHeight;
  renderPeople();
}
function setupQuestions(){
  flags.forEach((f,i)=>{
    const div=document.createElement('div');div.className='question';
    const title=document.createElement('b');title.textContent=names[i];
    const info=document.createElement('p');info.id=f+'Info';
    const boxes=document.createElement('div');boxes.className='choice';
    for(const [val,text] of choices){
      const b=button(text,()=>changed(()=>{row[f]=val}));
      b.id=f+'_'+val;b.setAttribute('aria-label',names[i]+' · '+text);boxes.append(b);
    }
    div.append(title,info,boxes);$('questions').append(div);
  });
}
function assist(){
  const data=Array.from({length:7},(_,i)=>rows[key('forecast',cam,idx-6+i)]);
  const missing=data.findIndex(d=>!d?.done);
  const box=$('comparison');
  box.replaceChildren();
  let di='Tăng ≥1 người, ≥50% và ≥'+num(cfg[cam].area*.04)+' người so với phút trước.';
  let ci='Phút trước ≥6 lượt, ≥75% cùng chiều. Nay ≥2 lượt ngược và nhiều hơn chiều cũ.';
  if(missing>=0){
    const t=idx-6+missing;
    const msg=document.createElement('div');
    msg.textContent='Thiếu '+data.filter(r=>!r?.done).length+'/7 đoạn Task 33 để so sánh. Xem video và tự đánh giá hoặc hoàn tất đếm trước.';
    box.append(msg,button('Mở Task 33 · '+clock(cfg[cam].windows[t].start_tick),()=>navigate('forecast',cam,t)));
  }else{
    const now=data[6],old=data.slice(0,6);
    const sum=f=>old.reduce((s,r)=>s+r[f],0);
    const prev=sum('person_ticks')/600,present=now.person_ticks/100;
    const a=sum('forward'),b=sum('reverse'),f=now.forward,r=now.reverse;
    const gain=present-prev,limit=Math.max(1,prev*.5,cfg[cam].area*.04);
    const density=gain+1e-9>=limit;
    const dominant=a+b>=6&&Math.max(a,b)*4>=(a+b)*3;
    const against=a>b?r:f,same=a>b?f:r;
    const qualifies=dominant&&against>=2&&against>same;
    const title=document.createElement('b');title.textContent='Từ 7 đoạn bạn đã xác nhận ở Task 33';
    const table=document.createElement('table');
    for(let line of [['Khoảng','TB người','Thuận','Ngược'],['60 giây trước',num(prev),a,b],['10 giây này',num(present),f,r]]){
      const tr=table.insertRow();
      for(let value of line)tr.insertCell().textContent=value;
    }
    box.append(title,table);
    di=(density?'Đạt':'Chưa đạt')+' ngưỡng · Thay đổi '+(gain>0?'+':'')+num(gain)+' người, cần tăng ≥'+num(limit)+'.';
    ci=dominant?(qualifies?'Đạt':'Chưa đạt')+' · Chiều chính cũ là '+(a>b?'thuận':'ngược')+'. Nay '+against+' lượt đối chiều, '+same+' cùng chiều.':
      'Chưa có chiều chính · Cần ≥6 lượt và ≥75% cùng chiều trong phút trước.';
  }
  label('density_spikeInfo',di);label('counterflowInfo',ci);
  label('gatheringInfo','≥3 người quanh cùng tâm 1,5 m, ≥70 khung mỗi đoạn trong 2 đoạn liền nhau.');
  for(let f of flags)for(let [val] of choices){
    const b=$(f+'_'+val),chosen=row[f]===val;
    b.classList.toggle('picked',chosen);b.setAttribute('aria-pressed',chosen);
  }
}
function renderRow(){
  if(document.activeElement!==$('notes'))$('notes').value=row.notes;
  if(mode==='forecast')renderCount();else assist();
  markers();$('undo').disabled=!undo.length;
}
function openLogin(){
  if(!canLeave())return;
  v.pause();label('loginError','');$('name').value=actor;
  $('cancel').hidden=!actor;$('login').showModal();$('name').focus();$('name').select();
}
$('login').oncancel=e=>{if(!actor)e.preventDefault()};
$('person').onclick=openLogin;
$('cancel').onclick=()=>$('login').close();
async function login(name){
  const state=await api('load',{name});
  review=state.review;actor=state.name;rev=state.rev;rows=state.rows;
  storage(location.pathname+'actor',actor);
  label('person',actor);saved();
  if($('login').open)$('login').close();
  const cursor=storage(cursorKey());
  let k=order().includes(cursor)?cursor:state.last;
  if(!order().includes(k)||(!cursor&&rows[k]?.done))k=(review?order():items()).find(t=>!rows[t]?.done)||order()[0];
  gotoKey(k);
}
$('loginForm').onsubmit=async e=>{
  e.preventDefault();
  const submit=e.target.querySelector('[type=submit]');submit.disabled=true;
  try{await login($('name').value)}catch(err){label('loginError',err.message)}
  finally{submit.disabled=false}
};
$('help').onclick=()=>{v.pause();$('guide').showModal()};
for(let b of document.querySelectorAll('.close'))b.onclick=()=>b.closest('dialog').close();
$('export').onclick=async()=>{
  if(!actor||!canLeave())return;
  v.pause();$('export').disabled=true;
  try{
    const out=await api('export',{name:actor,rev});
    label('exportTitle',out.count===665?'Đã xuất đủ 14 CSV':'Đã xuất bản nháp · 14 CSV');
    label('exportInfo',out.count+'/665 đoạn đã xác nhận. '+(out.count===665?'Gồm 7 tệp đếm và 7 tệp cảnh báo.':'Các đoạn chưa xác nhận được để trống. Tiếp tục ghi trên ứng dụng này.'));
    label('folder',out.path);$('zip').href=out.link;$('result').showModal();
  }catch(e){say(e.message)}finally{$('export').disabled=false}
};
document.addEventListener('keydown',e=>{
  if(!actor||document.querySelector('dialog[open]')||e.altKey||e.isComposing)return;
  const t=e.target, k=e.key.toLowerCase();
  if(t===$('initial')&&k==='enter'){e.preventDefault();t.blur();return}
  if(t===$('initial')&&[' ','f','r','arrowup','arrowdown','arrowleft','arrowright'].includes(k)){
    t.blur();
  }else if(t.matches('input:not([type=range]),textarea,select'))return;
  if(k==='escape'&&$('viewer').classList.contains('large')){$('expand').click();return}
  if(e.ctrlKey||e.metaKey){if(k==='z'){e.preventDefault();undoLast()}return}
  if(blocked||completing||!ready)return;
  if(e.repeat&&!['arrowleft','arrowright'].includes(k)){e.preventDefault();return}
  const actions={' ':toggle,'arrowleft':()=>seek(current-1),'arrowright':()=>seek(current+1),
    'enter':()=>$('done').click(),'z':()=>$('expand').click(),'v':()=>$('mask').click(),
    'home':()=>$('reset').click()};
  if(mode==='forecast'){
    Object.assign(actions,{arrowup:()=>delta(1),arrowdown:()=>delta(-1),'+':()=>delta(1),'-':()=>delta(-1),
      f:()=>addHit('F'),r:()=>addHit('R')});
    if(/^[0-9]$/.test(k))actions[k]=()=>countAt(current,+k);
  }
  if(actions[k]){e.preventDefault();actions[k]()}
});
// A clicked dropdown must not keep swallowing frame keys after making a choice.
for(const id of ['rate','slot'])$(id).addEventListener('change',()=>$(id).blur());
async function init(){
  cfg=await (await fetch('config')).json();cameras=Object.keys(cfg);
  await Promise.all(cameras.map(makeMask));
  for(const c of cameras){
    const b=button(c,()=>{
      const k=ids(mode,c).find(t=>!rows[key(mode,c,t)]?.done)??ids(mode,c)[0];
      navigate(mode,c,k>=0?k:first());
    });
    b.id='btn'+c;b.append(document.createElement('span'),document.createElement('i'));
    $('cams').append(b);
  }
  setupQuestions();select('forecast','CAM01',0);
  const known=storage(location.pathname+'actor');
  if(known)await login(known);else{saved();openLogin()}
}
init().catch(err=>{sync('Chưa kết nối được',true);say(err.message);label('loading','Không mở được dữ liệu. Mở lại từ tệp lệnh khởi động phiên.')});
