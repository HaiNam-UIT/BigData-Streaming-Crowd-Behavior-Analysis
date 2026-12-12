export default function({parentElement, data, setTriggerValue}) {
  const root = parentElement.querySelector(".player");
  const q = s => root.querySelector(s);
  const v = q("video"), slider = q("input");
  const max = data.frames - 1;
  slider.max = max;
  const frame = () => Math.min(max, Math.floor(v.currentTime * 10 + .00001));
  function refresh() {
    const f = frame();
    slider.value = f;
    q("output").textContent = "Frame " + f + " / " + max + "   ·   Nguồn " +
      (f + data.start) + "   ·   " + ((data.tick + f)/10).toFixed(1) + " s";
    q(".play").textContent = v.paused ? "▶ Phát" : "Ⅱ Dừng";
  }
  function seek(f) {
    v.pause();
    v.currentTime = (Math.min(max, Math.max(0, f)) + .5) / 10;
    refresh();
  }
  if (v.dataset.file !== data.file) {
    v.dataset.file = data.file;
    v.src = data.src;
    v.onloadedmetadata = () => seek(data.at);
  } else if (data.jump !== v.dataset.jump) {
    seek(data.at);
  }
  v.dataset.jump = data.jump;
  v.playbackRate = Number(q("select").value);
  q("select").onchange = e => v.playbackRate = Number(e.target.value);
  v.onplay = v.onpause = v.ontimeupdate = v.onseeked = refresh;
  v.onerror = () => q("output").textContent = "Không phát được video. Hãy dùng Chrome hoặc Edge.";
  slider.oninput = () => seek(Number(slider.value));
  v.onclick = q(".play").onclick = () => v.paused ? v.play() : v.pause();
  root.querySelectorAll("[data-step]").forEach(b => b.onclick = () => seek(frame()+Number(b.dataset.step)));
  function add(dir) {
    if (data.locked || v.readyState < 2 || v.seeking || root.dataset.busy === "1") return;
    v.pause();
    refresh();
    root.dataset.busy = "1";
    setTriggerValue("mark", {dir, frame:frame(), file:data.file, version:data.version, nonce:crypto.randomUUID()});
  }
  root.dataset.busy = "0";
  const dirs = {i:"IN",o:"OUT",f:"FORWARD",r:"REVERSE"};
  root.querySelectorAll("[data-dir]").forEach(b => {
    b.disabled = data.locked;
    b.onclick = () => add(b.dataset.dir);
  });
  function keys(e) {
    if (!root.isConnected) return;
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat ||
        e.composedPath().some(el => el.matches?.("textarea,select,input:not([type=range]),[contenteditable=true]"))) return;
    const k = e.key.toLowerCase();
    if (k === " ") q(".play").click();
    else if (k === "arrowleft" || k === "arrowright") seek(frame() + (k==="arrowleft"?-1:1)*(e.shiftKey?10:1));
    else if (dirs[k]) add(dirs[k]);
    else return;
    e.preventDefault();
    e.stopPropagation();
  }
  if (window.plazaKeys) window.removeEventListener("keydown",window.plazaKeys,true);
  window.plazaKeys = keys;
  window.addEventListener("keydown",keys,true);
  refresh();
  return () => window.removeEventListener("keydown",keys,true);
}
