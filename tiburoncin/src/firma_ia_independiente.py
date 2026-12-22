"""Firma IA independiente: editor local distribuido como código actualizable."""
import os
from pathlib import Path
from uuid import uuid4
import webbrowser
from src import config

HTML = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Firma transparente</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6ef;color:#18352e;font:16px system-ui,sans-serif}main{max-width:1000px;margin:auto;padding:clamp(24px,6vw,72px) 20px}h1{font:700 clamp(42px,8vw,82px)/.95 Georgia,serif;letter-spacing:-.055em;margin:0 0 18px}p{line-height:1.5}.intro{color:#4b6258;margin-bottom:28px}.panel{background:#fff;border:1px solid #d8e2d9;border-radius:22px;padding:clamp(16px,4vw,32px)}#drop{text-align:center;border:2px dashed #92ada1;border-radius:14px;padding:24px;background:#f5faf7}#drop.active{background:#dbf4e7}button{background:#184f3d;color:white;border:0;border-radius:9px;padding:12px 18px;font:inherit;font-weight:650;cursor:pointer}button:hover{background:#286b54}button:disabled{opacity:.5;cursor:default}button:focus-visible,input:focus-visible{outline:3px solid #477fc3;outline-offset:4px}.secondary{background:#e7f0ea;color:#1b4939}.secondary:hover{background:#d9eadf}small{display:block;margin-top:10px;color:#415e52}.comparison{margin:20px 0}.comparison figcaption{font-weight:650;margin-bottom:8px}.stage{position:relative;width:min(100%,var(--stage-width));margin:auto;aspect-ratio:var(--image-ratio);overflow:hidden;isolation:isolate;border-radius:12px;background:conic-gradient(#e6eae6 25%,white 0 50%,#e6eae6 0 75%,white 0) 0 0/20px 20px;box-shadow:0 0 0 1px #d8e2d9}.stage canvas{display:block}.stage #original{position:absolute;inset:0;width:100%;height:100%;clip-path:inset(0 calc(100% - var(--split)) 0 0)}.after-layer{position:absolute;inset:0;clip-path:inset(0 0 0 var(--split))}.stage #result{position:absolute;left:var(--result-x);top:var(--result-y);width:var(--result-w);height:var(--result-h)}.split-line{position:absolute;left:var(--split);inset-block:0;width:2px;background:white;transform:translateX(-50%);box-shadow:0 0 5px #18352e80;pointer-events:none}.split-knob{position:absolute;left:clamp(17px,var(--split),calc(100% - 17px));top:50%;transform:translate(-50%,-50%);border-radius:50%;display:grid;place-items:center;width:34px;height:34px;background:white;color:#184f3d;font-weight:bold;box-shadow:0 1px 7px #17362970;pointer-events:none}.compare-slider{position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize}.stage:focus-within{outline:3px solid #477fc3;outline-offset:4px}.compare-labels{width:min(100%,var(--stage-width));margin:8px auto 0;display:flex;justify-content:space-between;gap:12px;font-size:.875rem;color:#415e52}.sparkles{position:absolute;inset:0;pointer-events:none}.sparkles span{position:absolute;left:var(--x);top:var(--y);font-size:clamp(16px,4vw,34px);color:#fff9c9;text-shadow:0 0 10px #39946d,0 0 3px #184f3d;opacity:0}.sparkles.play span{animation:sparkle 620ms var(--delay) ease-out both}.sparkles.play::before{content:'';position:absolute;inset:0;background:linear-gradient(110deg,transparent 36%,#a8f9c879 49%,transparent 64%);animation:sweep 700ms ease-out both}@keyframes sparkle{0%{opacity:0;transform:translate(-50%,-50%) scale(.2)}40%{opacity:1;transform:translate(-50%,-70%) scale(1.15) rotate(20deg)}100%{opacity:0;transform:translate(-50%,-130%) scale(.5) rotate(45deg)}}@keyframes sweep{0%{transform:translateX(-100%)}100%{transform:translateX(100%)}}@media(prefers-reduced-motion:reduce){.sparkles{display:none}}.controls{display:flex;flex-wrap:wrap;gap:18px;align-items:center}.range{flex:1;min-width:170px}.range input{display:block;width:100%;accent-color:#184f3d}.privacy{color:#4b6258;font-size:.9rem}#status:empty{display:none}
</style>
</head>
<body>
<main>
<h1>Firma transparente</h1>
<p class="intro">Quita el fondo de una firma y descárgala como PNG.</p>
<section class="panel" aria-label="Editor de firma">
<div id="drop">
<button id="pick" type="button">Elegir imagen</button>
<input id="file" type="file" accept="image/png,image/jpeg,image/webp" hidden>
<small>Arrastra aquí una imagen JPG, PNG o WebP.</small>
</div>
<p id="status" role="status"></p>
<div id="editor" hidden>
<div class="controls" id="tools">
<label>Herramienta <select id="tool"><option value="move">Mover</option><option value="crop">Recortar</option><option value="erase">Borrador</option></select></label>
<button id="applyCrop" type="button">Aplicar recorte</button>
<label>Borrador <input id="brush" type="range" min="2" max="160" value="20"></label>
<label>Giro fino ° <input id="angle" type="number" min="-180" max="180" value="0" step="1" style="width:80px"></label>
<button id="rotate" type="button">Aplicar giro</button><button id="rotate90" type="button">Girar 90°</button>
<label>Escala % <input id="scale" type="number" min="10" max="200" value="100" style="width:80px"></label>
<button id="applyScale" type="button">Aplicar escala</button>
<button id="undo" type="button">Deshacer</button><button id="reset" type="button">Reiniciar original</button>
</div>
<p>Arrastra sobre la imagen para mover, seleccionar un recorte o borrar. Después revisa la comparación. Mover o ampliar puede dejar trazos fuera del lienzo: usa Deshacer para recuperarlos.</p>
<div style="position:relative;max-height:500px;overflow:auto;background:conic-gradient(#e6eae6 25%,white 0 50%,#e6eae6 0 75%,white 0) 0 0/20px 20px">
<canvas id="work" aria-label="Imagen editable de firma" style="width:100%;height:auto;display:block;touch-action:none"></canvas>
</div>
<figure id="comparison" class="comparison">
<figcaption>Antes y después</figcaption>
<div id="stage" class="stage" style="--split:50%">
<div class="after-layer"><canvas id="result" role="img" aria-label="Firma con fondo transparente"></canvas></div>
<canvas id="original" role="img" aria-label="Firma original"></canvas>
<div class="split-line" aria-hidden="true"></div>
<div class="split-knob" aria-hidden="true">↔</div>
<div id="sparkles" class="sparkles" aria-hidden="true">
<span style="--x:56%;--y:35%;--delay:95ms">✦</span>
<span style="--x:66%;--y:62%;--delay:170ms">✧</span>
<span style="--x:77%;--y:27%;--delay:245ms">✦</span>
<span style="--x:87%;--y:54%;--delay:300ms">✧</span>
</div>
<input id="split" class="compare-slider" type="range" min="0" max="100" value="50" aria-label="Comparar antes y después" aria-valuetext="50 % original, 50 % transparente">
</div>
<div class="compare-labels"><span>Antes · Imagen editada</span><span>Después · Transparente</span></div>
</figure>
<div class="controls">
<label class="range">Limpieza del fondo <output id="level">35</output><input id="strength" type="range" min="0" max="100" value="35"></label>
<label><input id="crop" type="checkbox" checked> Recortar márgenes</label>
<button id="download" type="button">Descargar PNG</button>
</div>
</div>
</section>
<p><button id="example" class="secondary" type="button">Probar con un ejemplo</button></p>
<p class="privacy">La imagen se procesa en tu navegador. Funciona mejor con tinta oscura sobre papel claro.</p>
</main>
<script>
const byId = (id) => document.getElementById(id);
const original = byId('original');
const result = byId('result');
const status = byId('status');
const stage = byId('stage');
const split = byId('split');
const sparkles = byId('sparkles');

function updateSplit() {
  stage.style.setProperty('--split', split.value + '%');
  split.setAttribute('aria-valuetext', split.value + ' % original, ' + (100 - split.value) + ' % transparente');
}
split.oninput = updateSplit;
const strength = byId('strength');
const download = byId('download');
const sourceContext = original.getContext('2d', { willReadFrequently: true });
let source;
let initialSource;
let originalTransparent = false;
let history = [];
let selection;
let gesture;
const work = byId('work');
const workContext = work.getContext('2d', {willReadFrequently:true});
let name = 'firma';
let revision = 0;
let frame;
const clamp = (value) => Math.min(1, Math.max(0, value));

function extractInk(source, strength) {
  const { width, height, data } = source;
  const cleaned = new Uint8ClampedArray(data.length);
  // Estimate paper color from the brightest opaque samples.
  const histograms = Array.from({ length: 3 }, () => new Uint32Array(256));
  let count = 0;
  let transparent = 0;
  for (let i = 0; i < data.length; i += 16) {
    if (data[i + 3] < 250) {
      if (data[i + 3] === 0) transparent++;
      continue;
    }
    count++;
    for (let channel = 0; channel < 3; channel++) histograms[channel][data[i + channel]]++;
  }
  const paper = histograms.map((histogram) => {
    let total = 0;
    for (let value = 255; value >= 0; value--) {
      total += histogram[value];
      if (total >= Math.max(1, count * .15)) return Math.max(value, 1);
    }
    return 255;
  });
  const cutoff = .025 + strength * .003;
  const preserveAlpha = originalTransparent;
  let left = width, top = height, right = -1, bottom = -1;
  for (let i = 0; i < data.length; i += 4) {
    if (!data[i + 3]) continue;
    const red = data[i], green = data[i + 1], blue = data[i + 2];
    const difference = Math.max(1 - red / paper[0], 1 - green / paper[1], 1 - blue / paper[2]);
    const ink = preserveAlpha ? 1 : clamp((difference - cutoff) / (.62 - cutoff));
    const alpha = Math.round(ink * data[i + 3]);
    if (!alpha) continue;
    // Reverse the paper blend to prevent light halos on colored documents.
    cleaned[i] = red;
    cleaned[i + 1] = green;
    cleaned[i + 2] = blue;
    if (!preserveAlpha && ink < 1) {
      for (let channel = 0; channel < 3; channel++) {
        cleaned[i + channel] = (data[i + channel] - paper[channel] * (1 - ink)) / ink;
      }
    }
    cleaned[i + 3] = alpha;
    const x = (i / 4) % width;
    const y = Math.floor(i / 4 / width);
    left = Math.min(left, x);
    top = Math.min(top, y);
    right = Math.max(right, x);
    bottom = Math.max(bottom, y);
  }
  return { cleaned, left, top, right, bottom };
}
function render() {
  frame = undefined;
  if (!source || gesture) return;
  drawWork();
  const { width, height } = source;
  const { cleaned, left, top, right, bottom } = extractInk(source, Number(strength.value));
  const found = right >= 0;
  const crop = byId('crop').checked && found;
  const pad = Math.max(4, Math.round(Math.min(width, height) * .02));
  const x = crop ? Math.max(0, left - pad) : 0;
  const y = crop ? Math.max(0, top - pad) : 0;
  result.width = crop ? Math.min(width, right + pad + 1) - x : width;
  result.height = crop ? Math.min(height, bottom + pad + 1) - y : height;
  result.getContext('2d').putImageData(new ImageData(cleaned, width, height), -x, -y);
  stage.style.setProperty('--result-x', (100 * x / width) + '%');
  stage.style.setProperty('--result-y', (100 * y / height) + '%');
  stage.style.setProperty('--result-w', (100 * result.width / width) + '%');
  stage.style.setProperty('--result-h', (100 * result.height / height) + '%');
  download.disabled = !found;
  status.textContent = found ? '' : 'No se detectaron trazos. Baja la limpieza o prueba una imagen con más contraste.';
}
function setSource(image, width, height) {
  const scale = Math.min(1, 3600 / Math.max(width, height));
  original.width = Math.max(1, Math.round(width * scale));
  original.height = Math.max(1, Math.round(height * scale));
  sourceContext.drawImage(image, 0, 0, original.width, original.height);
  source = sourceContext.getImageData(0, 0, original.width, original.height);
  initialSource = new ImageData(new Uint8ClampedArray(source.data), source.width, source.height);
  let alphaSamples=0, transparentSamples=0;
  for(let i=3;i<source.data.length;i+=16){alphaSamples++;if(source.data[i]<245)transparentSamples++;}
  originalTransparent=transparentSamples>alphaSamples*.1;
  history = []; selection = undefined; gesture = undefined;
  const ratio = original.width / original.height;
  stage.style.setProperty('--image-ratio', ratio);
  byId('comparison').style.setProperty('--stage-width', Math.min(630, 390 * ratio) + 'px');
  split.value = '50';
  updateSplit();
  byId('editor').hidden = false;
  render();
  sparkles.classList.remove('play');
  if (!download.disabled) {
    void sparkles.offsetWidth;
    sparkles.classList.add('play');
  }
}
async function load(file) {
  if (!file) return;
  if (file.size > 20000000) { status.textContent = 'El archivo debe pesar como máximo 20 MB.'; return; }
  const request = ++revision;
  if (!/\.(png|jpe?g|webp)$/i.test(file.name) && !/^image\/(png|jpeg|webp)$/.test(file.type)) {
    status.textContent = 'Elige una imagen JPG, PNG o WebP.';
    return;
  }
  status.textContent = 'Procesando imagen…';
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    if (request !== revision) return;
    if (image.naturalWidth * image.naturalHeight > 20000000) throw new Error('Imagen demasiado grande');
    name = file.name.replace(/\.[^.]+$/, '') || 'firma';
    setSource(image, image.naturalWidth, image.naturalHeight);
  } catch {
    if (request === revision) status.textContent = 'No se pudo abrir esta imagen. Prueba con otro archivo.';
  } finally {
    URL.revokeObjectURL(url);
  }
}

function copyData(data) { return new ImageData(new Uint8ClampedArray(data.data), data.width, data.height); }
function remember() {
  history.push(copyData(source));
  let bytes = history.reduce((sum,item)=>sum+item.data.byteLength,0);
  while (bytes>96000000 && history.length>1) bytes-=history.shift().data.byteLength;
  if (history.length>12) history.shift();
}
function drawWork() {
  work.width=source.width; work.height=source.height;
  workContext.putImageData(source,0,0);
  if(selection) {
    workContext.strokeStyle='#d32b31';workContext.lineWidth=Math.max(2,source.width/500);
    workContext.strokeRect(selection.x,selection.y,selection.w,selection.h);
  }
  byId('undo').disabled=!history.length;
}
function commit(data) {
  source=data;selection=undefined;
  original.width=data.width;original.height=data.height;sourceContext.putImageData(data,0,0);
  const ratio=data.width/data.height;
  stage.style.setProperty('--image-ratio',ratio);
  byId('comparison').style.setProperty('--stage-width',Math.min(630,390*ratio)+'px');
  render();
}
function canvasOf(data) {
  const canvas=document.createElement('canvas');canvas.width=data.width;canvas.height=data.height;
  canvas.getContext('2d').putImageData(data,0,0);return canvas;
}
function rotateImage(degrees) {
  if(gesture || !source || !Number.isFinite(degrees) || Math.abs(degrees)>180)return;
  const radians=degrees*Math.PI/180,c=Math.abs(Math.cos(radians)),s=Math.abs(Math.sin(radians));
  const width=Math.max(1,Math.ceil(source.width*c+source.height*s-1e-8));
  const height=Math.max(1,Math.ceil(source.width*s+source.height*c-1e-8));
  if(width*height>20000000){status.textContent='El giro excede el límite de 20 megapíxeles.';return;}
  const canvas=document.createElement('canvas');canvas.width=width;canvas.height=height;
  const ctx=canvas.getContext('2d');ctx.translate(width/2,height/2);ctx.rotate(radians);
  ctx.drawImage(canvasOf(source),-source.width/2,-source.height/2);
  remember();commit(ctx.getImageData(0,0,width,height));
}
byId('rotate').onclick=()=>rotateImage(Number(byId('angle').value));
byId('rotate90').onclick=()=>rotateImage(90);
byId('applyScale').onclick=()=>{
  const factor=Number(byId('scale').value)/100;
  if(gesture || !source || !Number.isFinite(factor) || factor<.1 || factor>2)return;
  const canvas=canvasOf(source),ctx=canvas.getContext('2d'),image=canvasOf(source);
  ctx.clearRect(0,0,canvas.width,canvas.height);
  ctx.drawImage(image,(canvas.width-source.width*factor)/2,(canvas.height-source.height*factor)/2,source.width*factor,source.height*factor);
  remember();commit(ctx.getImageData(0,0,canvas.width,canvas.height));
};
byId('applyCrop').onclick=()=>{
  if(gesture || !selection || selection.w<2 || selection.h<2){status.textContent='Selecciona un rectángulo sobre la imagen.';return;}
  const canvas=canvasOf(source),data=canvas.getContext('2d').getImageData(selection.x,selection.y,selection.w,selection.h);
  remember();commit(data);
};
byId('undo').onclick=()=>{if(!gesture && history.length)commit(history.pop());};
byId('reset').onclick=()=>{if(!gesture && initialSource){remember();commit(copyData(initialSource));}};
byId('tool').onchange=()=>{selection=undefined;drawWork();};
function point(event) {
  const rect=work.getBoundingClientRect();
  return {x:Math.max(0,Math.min(source.width,(event.clientX-rect.left)*source.width/rect.width)),
          y:Math.max(0,Math.min(source.height,(event.clientY-rect.top)*source.height/rect.height))};
}
function erase(a,b) {
  const ctx=workContext;
  ctx.globalCompositeOperation='destination-out';ctx.lineCap='round';ctx.lineJoin='round';
  ctx.lineWidth=Number(byId('brush').value);ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();
  ctx.beginPath();ctx.arc(b.x,b.y,ctx.lineWidth/2,0,Math.PI*2);ctx.fill();
  ctx.globalCompositeOperation='source-over';
}
work.onpointerdown=(event)=>{
  if(!source || gesture || (event.pointerType==='mouse' && event.button!==0))return;
  event.preventDefault();work.setPointerCapture(event.pointerId);
  const pos=point(event),mode=byId('tool').value;
  selection=undefined;drawWork();
  gesture={id:event.pointerId,start:pos,last:pos,mode,data:copyData(source),canvas:canvasOf(source)};
  if(mode!=='crop')remember();
  if(mode==='erase')erase(pos,pos);
};
work.onpointermove=(event)=>{
  if(!gesture || gesture.id!==event.pointerId)return;
  const pos=point(event),g=gesture;
  if(g.mode==='crop'){
    const x=Math.floor(Math.min(g.start.x,pos.x)),y=Math.floor(Math.min(g.start.y,pos.y));
    selection={x,y,w:Math.floor(Math.abs(pos.x-g.start.x)),h:Math.floor(Math.abs(pos.y-g.start.y))};drawWork();
  }else if(g.mode==='move'){
    workContext.clearRect(0,0,work.width,work.height);
    workContext.drawImage(g.canvas,pos.x-g.start.x,pos.y-g.start.y);
  }else erase(g.last,pos);
  g.last=pos;
};
function endGesture(event) {
  if(!gesture || gesture.id!==event.pointerId)return;
  const g=gesture;gesture=undefined;
  if(event.type==='pointercancel'){
    if(g.mode!=='crop')history.pop();
    selection=undefined;commit(g.data);
  }else if(g.mode!=='crop')commit(workContext.getImageData(0,0,work.width,work.height));
  if(work.hasPointerCapture(event.pointerId))work.releasePointerCapture(event.pointerId);
}
work.onpointerup=endGesture;work.onpointercancel=endGesture;
document.addEventListener('keydown',(event)=>{
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'&&!event.shiftKey){
    if(event.target.matches('input,textarea,select,[contenteditable]'))return;
    event.preventDefault();byId('undo').click();
  }
});
byId('pick').onclick = () => byId('file').click();
byId('file').onchange = (event) => {
  load(event.target.files[0]);
  event.target.value = '';
};
const drop = byId('drop');
drop.ondragover = (event) => {
  event.preventDefault();
  drop.classList.add('active');
};
drop.ondragleave = () => drop.classList.remove('active');
drop.ondrop = (event) => {
  event.preventDefault();
  drop.classList.remove('active');
  load(event.dataTransfer.files[0]);
};
strength.oninput = () => {
  byId('level').value = strength.value;
  if (frame === undefined) frame = requestAnimationFrame(render);
};
byId('crop').onchange = render;
download.onclick = () => {
  const filename = name + '-transparente.png';
  result.toBlob((blob) => {
    if (!blob) {
      status.textContent = 'No se pudo generar el PNG.';
      return;
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }, 'image/png');
};
byId('example').onclick = () => {
  revision++;
  name = 'firma-ejemplo';
  const canvas = document.createElement('canvas');
  canvas.width = 740;
  canvas.height = 340;
  const ctx = canvas.getContext('2d');
  const paper = ctx.createLinearGradient(0, 0, 740, 340);
  paper.addColorStop(0, '#fffaf0');
  paper.addColorStop(1, '#eae3d5');
  ctx.fillStyle = paper;
  ctx.fillRect(0, 0, 740, 340);
  ctx.strokeStyle = '#193b83';
  ctx.lineWidth = 7;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(108, 239);
  ctx.bezierCurveTo(152, 218, 216, 64, 246, 74);
  ctx.bezierCurveTo(280, 85, 196, 254, 216, 239);
  ctx.bezierCurveTo(255, 192, 289, 137, 305, 154);
  ctx.bezierCurveTo(318, 169, 269, 224, 302, 216);
  ctx.bezierCurveTo(365, 202, 347, 151, 329, 172);
  ctx.bezierCurveTo(293, 212, 381, 221, 410, 172);
  ctx.bezierCurveTo(433, 130, 392, 211, 423, 200);
  ctx.bezierCurveTo(464, 175, 515, 176, 580, 132);
  ctx.moveTo(160, 269);
  ctx.bezierCurveTo(276, 255, 400, 233, 622, 222);
  ctx.stroke();
  setSource(canvas, canvas.width, canvas.height);
};
</script>
</body>
</html>
"""


def preparar_editor():
    from src.firmas_compartidas import _sin_redireccion
    folder=_sin_redireccion(config.DATA_DIR/'herramientas')
    folder.mkdir(parents=True,exist_ok=True)
    target=_sin_redireccion(folder/'FirmaIA.html')
    temporary=folder/('.firma_ia_'+uuid4().hex+'.tmp')
    try:
        temporary.write_text(HTML,encoding='utf-8')
        os.replace(temporary,target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def main():
    webbrowser.open(preparar_editor().as_uri())


if __name__=='__main__':main()
