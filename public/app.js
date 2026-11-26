const $ = s => document.querySelector(s);
const urlEl = $("#url"), msgEl = $("#msg");
let scanData = [];

function setMsg(t, cls=""){ msgEl.textContent = t; msgEl.className = "msg " + cls; }
function getUrls(){ return urlEl.value.split("\n").map(s=>s.trim()).filter(Boolean); }
function fmtSize(b){ if(!b) return "0 B"; const u=["B","KB","MB","GB"]; let i=0; while(b>=1024&&i<3){b/=1024;i++} return b.toFixed(1)+" "+u[i]; }
function fmtDur(s){ if(!s) return ""; s=Math.round(s); return Math.floor(s/60)+":"+String(s%60).padStart(2,"0"); }
function esc(s){ return String(s||"").replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
// Bangun elemen via DOM (tanpa innerHTML) — semua teks lewat textContent, kebal XSS.
function el(tag, cls, txt){ const e = document.createElement(tag); if(cls) e.className = cls; if(txt != null) e.textContent = txt; return e; }
async function post(path, body){
  const r = await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body||{})});
  const d = await r.json().catch(()=>({}));
  if(!r.ok) throw new Error((d.error || ("HTTP "+r.status)) + (d.hint ? "\n💡 "+d.hint : ""));
  return d;
}
function extras(){
  return {
    quality: $("#quality").value, audio: $("#audio").checked,
    stream: $("#stream").value.trim(), referer: $("#referer").value.trim(),
    browser: $("#browser").value
  };
}
async function startDownload(smart){
  const urls = getUrls(), ex = extras();
  if(!urls.length && !ex.stream) return setMsg("Tempel link-nya dulu ya (atau isi Link stream di Pengaturan lanjutan).", "err");
  try{
    const d = await post("/api/download",{urls, smart: !!smart, ...ex});
    setMsg("✅ "+d.jobs.length+" download masuk antrean, lihat progres di bawah.", "ok");
    switchTab("panel-jobs");
  }catch(e){ setMsg("❌ "+e.message, "err"); }
  pollJobs();
}
$("#btnDownload").onclick = () => startDownload(false);
$("#btnSmart").onclick = () => startDownload(true);

$("#btnPaste").onclick = async () => {
  try{ urlEl.value = await navigator.clipboard.readText(); urlEl.focus(); }
  catch(e){ urlEl.focus(); setMsg("Izin clipboard ditolak browser — tempel manual (Ctrl+V) ya.", "err"); }
};

// bookmarklet + ?url=
$("#bookmarklet").href = "javascript:(()=>{window.open('" + location.origin + "/?url='+encodeURIComponent(location.href))})()";
(function(){
  const q = new URLSearchParams(location.search);
  if(q.get("url")){ urlEl.value = q.get("url"); history.replaceState(null,"",location.pathname); }
})();

// tabs (HP)
function switchTab(id){
  document.body.dataset.tab = id;
  document.querySelectorAll("#tabbar button").forEach(b=>b.classList.toggle("on", b.dataset.tab===id));
  try{ localStorage.setItem("mbegal-tab", id); }catch(e){}
}
document.querySelectorAll("#tabbar button").forEach(b=>b.onclick = ()=>switchTab(b.dataset.tab));
switchTab((()=>{ try{ return localStorage.getItem("mbegal-tab") || "panel-add"; }catch(e){ return "panel-add"; } })());

$("#btnInfo").onclick = async () => {
  const urls = getUrls();
  if(!urls.length) return setMsg("Tempel link-nya dulu ya.", "err");
  setMsg("Mengambil info...");
  $("#btnInfo").disabled = true;
  try{
    const d = await post("/api/info",{url:urls[0]});
    setMsg("");
    $("#infoCard").classList.remove("hidden");
    $("#infoThumb").src = d.thumbnail || "";
    $("#infoTitle").textContent = d.title || "(tanpa judul)";
    $("#infoMeta").textContent = [d.uploader, d.duration?("Durasi "+fmtDur(d.duration)):"", d.source?("Sumber: "+d.source):""].filter(Boolean).join(" • ");
    $("#infoFormats").textContent = d.heights && d.heights.length ? ("Kualitas tersedia: "+d.heights.join("p, ")+"p") : "";
  }catch(e){ setMsg("❌ "+e.message, "err"); $("#infoCard").classList.add("hidden"); }
  $("#btnInfo").disabled = false;
};

$("#btnScan").onclick = async () => {
  const urls = getUrls();
  if(!urls.length) return setMsg("Tempel link halamannya dulu ya.", "err");
  const useBrowser = $("#scanBrowser").checked;
  setMsg(useBrowser ? "Memindai pakai browser… (bisa ±1 menit)" : "Memindai halaman… (bisa sampai ±20 detik)");
  $("#btnScan").disabled = true;
  try{
    const d = await post("/api/scan",{url:urls[0], browser:useBrowser});
    scanData = d.items || [];
    const card = $("#scanCard");
    if(!scanData.length){
      setMsg("Pindai selesai: tidak ditemukan video/playlist di halaman itu. Coba centang 'Pindai pakai browser' di Pengaturan lanjutan, atau klik Download langsung.", "err");
      card.style.display = "none";
    } else {
      setMsg("✅ Pindai selesai: "+scanData.length+" item ditemukan.", "ok");
      card.style.display = "flex";
      renderScan();
    }
  }catch(e){ setMsg("❌ "+e.message, "err"); }
  $("#btnScan").disabled = false;
};
function renderScan(){
  const box = $("#scanItems");
  box.textContent = "";
  scanData.forEach((it,i)=>{
    const lab = el("label","scan-item");
    const cb = el("input"); cb.type = "checkbox"; cb.className = "scan-check"; cb.dataset.i = i; cb.checked = true;
    cb.addEventListener("change", updateScanCount);
    lab.append(cb);
    if(it.thumb){
      const img = el("img"); img.src = it.thumb; img.alt = "";
      img.style.cssText = "width:72px;height:44px;object-fit:cover;border-radius:6px;flex:none";
      lab.append(img);
    }
    const span = el("span","n"); span.append(document.createTextNode(it.name || ""));
    const sm = el("small");
    const kindTxt = it.pick ? "Mode klik nama (URL bersama)" : (it.kind==="page" ? "Entri playlist/halaman" : "File langsung");
    sm.append(document.createTextNode(kindTxt + (it.size ? (" • "+fmtSize(it.size)) : "")));
    sm.append(el("br"));
    sm.append(document.createTextNode(it.url || "(dibuka lewat klik nama di halaman)"));
    span.append(sm);
    lab.append(span);
    box.append(lab);
  });
  updateScanCount();
}
function updateScanCount(){
  const n = document.querySelectorAll(".scan-check:checked").length;
  $("#btnScanDownload").textContent = "⬇ Unduh Terpilih ("+n+")";
}
$("#btnScanAll").onclick = () => {
  const boxes = document.querySelectorAll(".scan-check");
  const allChecked = [...boxes].every(b=>b.checked);
  boxes.forEach(b=>b.checked = !allChecked);
  updateScanCount();
};
$("#btnScanDownload").onclick = async () => {
  const items = [...document.querySelectorAll(".scan-check:checked")].map(c=>{
    const it = scanData[+c.dataset.i];
    return {url: it.url || "", pick: it.pick || "", name: it.name || ""};
  });
  if(!items.length) return setMsg("Centang dulu item yang mau diunduh.", "err");
  try{
    await post("/api/download",{items, page: getUrls()[0] || "", ...extras(), stream:""});
    setMsg("✅ "+items.length+" unduhan dari hasil pindai dimulai.", "ok");
    switchTab("panel-jobs");
    pollJobs();
  }catch(e){ setMsg("❌ "+e.message, "err"); }
};

$("#btnTeraCookie").onclick = async () => {
  const v = $("#teraCookie").value.trim();
  if(!v) return setMsg("Tempel cookie Terabox-nya dulu ya.", "err");
  try{
    const r = await post("/api/terabox-cookie",{cookie:v});
    if(r.set){ $("#teraCookie").value = ""; setMsg("✅ Cookie Terabox tersimpan. Link Terabox sekarang bisa diunduh.", "ok"); pollJobs(); }
  }catch(e){ setMsg("❌ "+e.message, "err"); }
};
$("#btnClearDone").onclick = async () => { await post("/api/jobs/clear",{}).catch(()=>{}); pollJobs(); };
$("#btnClearErr").onclick = async () => { await post("/api/jobs/clear",{errors:true}).catch(()=>{}); pollJobs(); };

// ---- Simpan otomatis ke perangkat yang mengakses ----
const AUTO_KEY = "mbegal_autosave";
const autoEl = $("#autosave");
const savedJobs = new Set();          // id job yang sudah diunduh ke perangkat
function autoSaveOn(){ try{ return localStorage.getItem(AUTO_KEY) === "1"; }catch(e){ return false; } }
if(autoEl){
  try{ autoEl.checked = autoSaveOn(); }catch(e){}
  autoEl.onchange = () => { try{ localStorage.setItem(AUTO_KEY, autoEl.checked ? "1" : "0"); }catch(e){} };
}
function saveToDevice(name){
  const a = document.createElement("a");
  a.href = "/files/" + encodeURIComponent(name) + "?dl=1";
  a.download = name; a.rel = "noopener"; a.style.display = "none";
  document.body.appendChild(a); a.click(); a.remove();
}

const chipMap = {
  queued:["chip","Di antrean"], downloading:["chip run","Mengunduh"], processing:["chip run","Memproses"],
  done:["chip done","Selesai"], duplicate:["chip dup","Sudah ada (kembar)"], error:["chip err","Gagal"]
};

// ---- Render job dengan "bejana air" + update di tempat (animasi tak terputus) ----
const jobEls = new Map();   // id job -> referensi elemen
function makeJobEl(){
  const root = el("div","job");
  const row  = el("div","jrow");
  const ball = el("div","waterball");
  const water = el("div","water");
  const glyph = el("div","wglyph");
  ball.append(water, glyph);
  const bodyEl = el("div","jbody");
  const t = el("div","t");
  const ttext = el("span","ttext");
  const chip = el("span","chip");
  t.append(ttext, chip);
  const sub = el("div","s");
  const errLine = el("div","s err"); errLine.style.display = "none";
  const det = el("details","joblog");
  const sum = el("summary", null, "Log");
  const pre = el("pre");
  det.append(sum, pre); det.style.display = "none";
  bodyEl.append(t, sub, errLine, det);
  row.append(ball, bodyEl);
  root.append(row);
  return {root, water, glyph, ttext, chip, sub, errLine, det, pre};
}
function updateJobEl(refs, j){
  refs.root.className = "job " + j.status;
  refs.ttext.textContent = j.title || j.filename || j.url || "";
  const [cls,label] = chipMap[j.status] || ["chip", j.status];
  refs.chip.className = cls; refs.chip.textContent = label;
  let sub = j.stream || j.url || "";
  if(j.status==="downloading") sub += " • "+j.percent+"% • "+(j.speed||"")+" • ETA "+(j.eta||"");
  if(j.size) sub += " • "+fmtSize(j.size);
  refs.sub.textContent = sub;
  if(j.status==="error" && j.error){ refs.errLine.textContent = j.error; refs.errLine.style.display = ""; }
  else refs.errLine.style.display = "none";
  // level air
  const full = (j.status==="done" || j.status==="duplicate");
  const pct = Math.max(0, Math.min(100, full ? 100 : (j.percent||0)));
  refs.water.style.transform = "translateY("+(100-pct)+"%)";
  // glyph tengah: centang / silang / persen / titik
  refs.glyph.textContent = "";
  if(full){ refs.glyph.textContent = "✓"; }
  else if(j.status==="error"){ refs.glyph.textContent = "✕"; }
  else if(pct > 0){ refs.glyph.textContent = pct + "%"; }
  else { const dots = el("span","wdots"); dots.append(el("i"), el("i"), el("i")); refs.glyph.append(dots); }
  // log
  if(j.log && j.log.length){ refs.pre.textContent = j.log.join("\n"); refs.det.style.display = ""; }
  else refs.det.style.display = "none";
}
async function pollJobs(){
  try{
    const r = await fetch("/api/jobs"); const d = await r.json();
    if(d.max_parallel) $("#queueInfo").textContent = "• maks "+d.max_parallel+" paralel"+(d.auth?" • password aktif 🔒":"");
    const tc = $("#teraCookieStatus");
    if(tc) tc.textContent = d.terabox_cookie ? "• tersimpan ✓ (isi lagi untuk mengganti)" : "• belum diisi — link Terabox akan ditolak";
    const badge = $("#sniffBadge");
    if(d.sniffer){ badge.style.display = "inline-block"; }
    const activeN = d.jobs.filter(j=>["queued","downloading","processing"].includes(j.status)).length;
    const tb = $("#tabBadge");
    tb.style.display = activeN ? "inline-block" : "none"; tb.textContent = activeN;
    const box = $("#jobs");
    if(!d.jobs.length){
      box.textContent = ""; jobEls.clear();
      box.append(el("p","empty","Belum ada proses berjalan."));
    } else {
      const seen = new Set();
      d.jobs.forEach(j=>{
        seen.add(j.id);
        let refs = jobEls.get(j.id);
        if(!refs){ refs = makeJobEl(); jobEls.set(j.id, refs); }
        updateJobEl(refs, j);
        box.append(refs.root);   // pindah ke urutan benar (tak me-reset animasi)
      });
      jobEls.forEach((refs,id)=>{ if(!seen.has(id)){ refs.root.remove(); jobEls.delete(id); } });
      const ph = box.querySelector(".empty"); if(ph) ph.remove();
    }
    // Auto-simpan ke perangkat ini begitu job selesai (sekali per job)
    if(autoSaveOn()) d.jobs.forEach(j=>{
      if(j.status==="done" && j.filename && !savedJobs.has(j.id)){
        savedJobs.add(j.id);
        saveToDevice(j.filename);
      }
    });
    if(activeN) setTimeout(pollJobs, 1000); else loadFiles();
  }catch(e){}
}

async function loadFiles(){
  try{
    const r = await fetch("/api/files"); const d = await r.json();
    const box = $("#files");
    box.textContent = "";
    if(!d.files.length){ box.append(el("p","empty","Belum ada file.")); return; }
    d.files.forEach(f=>{
      const row = el("div","file");
      const n = el("div","n"); n.append(document.createTextNode(f.name));
      n.append(el("small", null, fmtSize(f.size) + " • " + new Date(f.mtime*1000).toLocaleString("id-ID")));
      const play = el("a", null, "▶ Putar"); play.href = "/files/"+encodeURIComponent(f.name); play.target = "_blank";
      const save = el("a", null, "⬇ Simpan"); save.href = "/files/"+encodeURIComponent(f.name)+"?dl=1";
      const del = el("button", null, "Hapus"); del.addEventListener("click", ()=>delFile(f.name));
      row.append(n, play, save, del);
      box.append(row);
    });
  }catch(e){}
}
async function delFile(name){
  if(!confirm("Hapus file ini?")) return;
  await post("/api/delete",{name}).catch(()=>{});
  loadFiles();
}

// ---- Catatan (notes) ----
const notesEl = $("#notes"), notesStatus = $("#notesStatus");
let notesRev = -1, notesDirty = false, notesTimer = null, notesSaving = false;
async function loadNotes(){
  try{
    const r = await fetch("/api/notes"); const d = await r.json();
    if(notesRev === -1){ notesEl.value = d.text || ""; notesRev = d.rev; notesStatus.textContent = "Dimuat • rev "+d.rev; return; }
    if(!notesDirty && !notesSaving && d.rev !== notesRev){ notesEl.value = d.text || ""; notesRev = d.rev; notesStatus.textContent = "Diperbarui dari perangkat lain • rev "+d.rev; }
  }catch(e){}
}
notesEl.addEventListener("input", ()=>{
  notesDirty = true; notesStatus.textContent = "Mengetik…";
  clearTimeout(notesTimer);
  notesTimer = setTimeout(saveNotes, 700);
});
async function saveNotes(){
  notesSaving = true; notesStatus.textContent = "Menyimpan…";
  try{
    const d = await post("/api/notes",{text: notesEl.value});
    notesRev = d.rev; notesDirty = false; notesStatus.textContent = "Tersimpan • rev "+d.rev;
  }catch(e){ notesStatus.textContent = "Gagal menyimpan, mencoba lagi…"; notesTimer = setTimeout(saveNotes, 4000); }
  notesSaving = false;
}
$("#btnNotesCopy").onclick = async () => {
  try{ await navigator.clipboard.writeText(notesEl.value); notesStatus.textContent = "Catatan disalin."; }
  catch(e){ notesEl.select(); document.execCommand("copy"); }
};
loadNotes(); setInterval(loadNotes, 5000);

pollJobs(); loadFiles();
