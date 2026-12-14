import * as T from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
const $=n=>document.getElementById(n), bank=JSON.parse($('data').textContent);
$('data').remove();
const count=bank.items.length/4, two=n=>String(n).padStart(2,'0');
const escapeText=v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const tierColors=['#b6ddf2','#d4acff','#ffb16c','#ffdd92'], romans=['I','II','III','IV'];
const paths={
 sound:'M11 5L6 9H3V15H6L11 19ZM15 8Q19 12 15 16M18 5Q25 12 18 19',mute:'M11 5L6 9H3V15H6L11 19ZM16 9L22 15M22 9L16 15',
 grid:'M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z',
 box:'M12 2L22 7V17L12 22L2 17V7ZM2 7L12 12L22 7M12 12V22',
 reset:'M3 4V10H9M3 10A9 9 0 1 1 5 18',
 wave:'M2 10V14M6 6V18M10 3V21M14 7V17M18 5V19M22 9V15',
 reload:'M3 11A9 9 0 0 1 19 6L21 9M21 4V9H16M21 13A9 9 0 0 1 5 18L3 15M3 20V15H8',
 reload_empty:'M3 5H21V19H3ZM7 12H17',equip:'M4 18L12 10L20 18M4 11L12 3L20 11',
 sprint:'M2 6H8M3 11H12M1 16H7M12 4L21 12L12 20',stop:'M6 6H18V18H6Z',play:'M6 4L20 12L6 20Z'
};
const icon=n=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[n]+'"/></svg>';
let idx=1,grade=4,compare=false,mute=false,serial=0,clip='idle',clock=0,job=0,looping=false,audio=null,waitTimer=0;
let scene,camera,renderer,root,tracks,parts=[],size=1,loading=false,rot=-.37,pitch=.23,zoom=1,zoff=0,off=0,last=0,dirty=true;
const skins=()=>bank.items.slice((idx-1)*4,idx*4), active=()=>skins()[grade-1];
function init(){
 try{
  renderer=new T.WebGLRenderer({alpha:true,antialias:true,canvas:$('gpu'),powerPreference:'low-power',preserveDrawingBuffer:false});
  renderer.setPixelRatio(Math.min(2,devicePixelRatio||1));renderer.toneMapping=T.ACESFilmicToneMapping; renderer.toneMappingExposure=.91;
  scene=new T.Scene();camera=new T.PerspectiveCamera(26,2,.005,12);camera.up.set(0,0,1);
  const room=new RoomEnvironment(),pmrem=new T.PMREMGenerator(renderer);
  scene.environment=pmrem.fromScene(room,.032).texture;scene.environmentIntensity=.55;scene.environmentRotation.y=.85;scene.environmentRotation.x=.78;room.dispose();pmrem.dispose();
  const lights=[[0xfff6e9,2.12,2,-1,4],[0xffe0bd,1.26,-2,2,3],[0xb8daff,1.06,1,2,-3],[0x9dd9ff,1.48,-1,-2,1]];
  for(const [c,e,x,y,z] of lights){let l=new T.DirectionalLight(c,e);l.position.set(x,y,z);scene.add(l)}
  scene.add(new T.HemisphereLight(0xfaefff,0x647187,.37));
 }catch(e){renderer=null;fallback()}
}
function fallback(){ $('gpu').hidden=true;$('still').hidden=false;$('help').textContent='静态预览 · 可试听';$('reset').hidden=true;for(const x of ['sprint','reload_empty'])$('bar').querySelector('[data-name='+x+']').disabled=true }
function bytes(s){let a=atob(s),b=new Uint8Array(a.length);for(let i=0;i<a.length;i++)b[i]=a.charCodeAt(i);return b}
async function unzip(s){let stream=new Blob([bytes(s)]).stream().pipeThrough(new DecompressionStream('deflate'));return await new Response(stream).arrayBuffer()}
async function partset(k,frame){
 const d=bank.mesh[k];
 const data=JSON.parse(new TextDecoder().decode(await unzip(d.shape)));
 const [map,orm,emi]=await Promise.all([d.paint,d.pbr,d.emit].map(url=>new T.TextureLoader().loadAsync(url)));
 map.colorSpace=emi.colorSpace=T.SRGBColorSpace;map.anisotropy=4;
 const ma=new T.MeshStandardMaterial({map,roughnessMap:orm,metalnessMap:orm,metalness:1,roughness:1,emissiveMap:emi,emissive:0xffffff,emissiveIntensity:1.52});
 const entries=await Promise.all(Object.entries(data.parts).map(async ([name,val])=>{
  let b=new DataView(await unzip(val)),len=b.byteLength/10,pts=new Float32Array(len*3),uv=new Float32Array(len*2);
  for(let i=0;i<len;i++){let offset=i*10;for(let j=0;j<3;j++)pts[3*i+j]=b.getInt16(offset+2*j,true)/32000;uv[2*i]=b.getUint16(offset+6,true)/65535;uv[2*i+1]=b.getUint16(offset+8,true)/65535}
  let geo=new T.BufferGeometry();geo.setAttribute('position',new T.BufferAttribute(pts,3));geo.setAttribute('uv',new T.BufferAttribute(uv,2));if(data.normals?.[name]){
    const ns=new Int16Array(await unzip(data.normals[name]));
    if(ns.length!==pts.length)throw new Error('Normals do not match geometry');
    geo.setAttribute('normal',new T.BufferAttribute(ns,3,true));
  }else geo.computeVertexNormals();
  if(frame)geo.translate(...d.offset);
  let ob=new T.Mesh(geo,ma);ob.name=name;return ob
 }));return {entries,tracks:data.tracks}
}
function dispose(objs){
 const mats=new Set(objs.map(o=>o.material));
 for(const o of objs)o.geometry.dispose();
 for(const ma of mats){ma.map.dispose();ma.roughnessMap.dispose();ma.emissiveMap.dispose();ma.dispose()}
}
async function load(){
 const s=active(),seq=++serial;
 $('still').src=s.pic;$('still').hidden=false;$('gpu').hidden=true;$('viewport').dataset.loaded='';
 clip='idle';clock=performance.now();zoff=0;
 if(!renderer)return;
 loading=true;
 try{
  const [a,b]=await Promise.all([partset(s.id,false),s.extra?partset(s.extra,true):Promise.resolve({entries:[]})]);
  const next=a.entries.concat(b.entries);
  if(seq!==serial){dispose(next);return}
  if(root){scene.remove(root);dispose(parts)}
  parts=next;tracks=a.tracks;root=new T.Group();root.add(...parts);scene.add(root);
  let box=new T.Box3().setFromObject(root),D=box.getSize(new T.Vector3()),C=box.getCenter(new T.Vector3());root.position.copy(C).multiplyScalar(-1);
  size=D.y;off=D.z;loading=false;$('gpu').hidden=false;$('still').hidden=true;
  reset();resize();render(performance.now());$('viewport').dataset.loaded=s.id;
 }catch(e){console.warn(e);loading=false;fallback()}
}
function reset(){rot=-.308;pitch=.232;zoom=1;dirty=true}
function resize(){
 if(!renderer||compare)return;let el=$('viewport'),w=el.clientWidth,h=el.clientHeight;
 if(w&&h){renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();dirty=true}
}
const mixQ=new T.Quaternion(),mv=new T.Vector3();let fitted=0,previousKey='';
function fitDistance(){
 const key=[rot,pitch,camera.aspect,serial].join('/');
 if(key===previousKey)return fitted;
 previousKey=key;
 const ca=Math.cos(rot),sa=Math.sin(rot),cb=Math.cos(pitch),sb=Math.sin(pitch);
 const a=camera.aspect,C=root.position;let mx=0;
 for(const ob of parts){
   const pt=ob.geometry.attributes.position.array;
   for(let i=0;i<pt.length;i+=3){
     const x=pt[i]+C.x,y=pt[i+1]+C.y,z=pt[i+2]+C.z;
     const dx=x*ca+y*sa,dy=y*ca-x*sa,dz=z*cb-dx*sb;
     mx=Math.max(mx,dx*cb+z*sb+Math.max(Math.abs(dy)/a,Math.abs(dz))*4.72);
   }
 }
 fitted=mx;return mx
}
function render(now){
 if(!renderer||!root||loading||compare||document.hidden)return;
 const delta=(now-clock)/1000,pos=delta*30;
 if(clip!=='idle'&&pos>=tracks[clip].length-1){clip='idle';clock=now;markButton('');$('status').textContent='';}
 const seq=tracks[clip],f=clip==='idle'?((now-clock)*.03)%(seq.length-1):Math.min(pos,seq.length-1);
 const j=Math.max(0,Math.floor(f)),k=Math.min(j+1,seq.length-1);
 for(const ob of parts){
  let a=seq[j][ob.name],b=seq[k][ob.name];if(!a||!b)continue;
  ob.position.fromArray(a).lerp(mv.fromArray(b),f-j);
  ob.quaternion.fromArray(a,3).slerp(mixQ.fromArray(b,3),f-j);
 }
 let lift=clip.startsWith('reload')?Math.sin(Math.PI*f/(seq.length-1)):0;
 let dist=Math.max(Math.max(size*1.175/camera.aspect,off*1.285)/.4618,fitDistance())*(1+lift*.47)/zoom;
 const z=-lift*off*.3;
 camera.position.set(dist*Math.cos(rot)*Math.cos(pitch),dist*Math.sin(rot)*Math.cos(pitch),dist*Math.sin(pitch)+z);camera.lookAt(0,0,z);
 renderer.render(scene,camera);last=now;dirty=false;
}
function tick(now){if(dirty||now-last>(clip==='idle'?32:14))render(now);requestAnimationFrame(tick)}
function markButton(k){for(const b of $('bar').children)b.classList.toggle('active',b.dataset.name===k)}
function playSound(kind,done){
 if(audio){audio.onended=null;audio.pause()}
 if(mute){if(done)waitTimer=setTimeout(done,720);return}
 const sound=active().audio[kind];audio=new Audio(sound);audio.volume=.67;
 if(done)audio.onended=done;
 audio.play().catch(()=>{if(done)done()})
}
function act(name){
 stop();if(!compare&&renderer&&tracks&&!loading){
  clip=tracks[name]?name:'idle';clock=performance.now();dirty=true;
  if(clip!=='idle')markButton(clip)
 }
 if(name!=='sprint')playSound(name==='equip'?'E':name==='shoot'?'S':'R')
}
function stop(){
 clearTimeout(waitTimer);job++;looping=false;
 if(audio){audio.onended=null;audio.pause();audio=null}
 $('chain').innerHTML=icon('wave')+'连听四档';$('status').textContent='';markButton('')
}
function listen(){
 if(looping){stop();return}
 stop();if(mute)toggleSound();
 looping=true;let id=job;let t=1;
 $('chain').innerHTML=icon('stop')+'停止连听';
 function advance(){
   if(job!==id)return;
   if(t>4){stop();return}
   pick(idx,t++);$('status').textContent='试听中　'+active().tier;
   playSound('S',()=>{if(job===id)waitTimer=setTimeout(advance,415)})
 }
 advance();
}
function toggleSound(){mute=!mute;if(audio)audio.muted=mute;$('sound').innerHTML=icon(mute?'mute':'sound');$('sound').title=mute?'开启声音':'静音'}
function pick(i,t){
 idx=i;grade=t;let s=active();const col=tierColors[t-1],lit=s.colors[t===4?2:0];
 document.documentElement.style.setProperty('--a',col);document.documentElement.style.setProperty('--light',lit.match(/../g).map(v=>parseInt(v,16)).join(','));
 $('n').textContent=two(idx)+'　/　'+two(count);$('category').textContent=s.typ;$('en').textContent=s.english;
 $('title').textContent=s.short;$('desc').textContent=s.note+'。';$('voice').innerHTML=icon('wave')+escapeText(s.voice);
 $('tiers').innerHTML=skins().map((a,j)=>'<button class="tier '+(j+1===t?'selected':'')+'" style="--t:'+tierColors[j]+'" data-t="'+(j+1)+'"><img src="'+a.thumb+'" alt=""><span><span class="rank">'+romans[j]+'　'+escapeText(a.tier)+'</span><span class="name">'+escapeText(a.skin)+'</span></span><i class="dot"></i></button>').join('');
 for(let b of $('houses').children)b.classList.toggle('selected',Number(b.dataset.i)===i);
 if(compare){
   $('quad').innerHTML=skins().map((a,j)=>'<button class="card '+(j+1===t?'selected':'')+'" style="--t:'+tierColors[j]+'" data-t="'+(j+1)+'"><img src="'+a.pic+'" alt=""><b>'+escapeText(a.tier)+'　/　'+escapeText(a.skin)+'</b></button>').join('')
 }else load();
}
function mode(){
 stop();compare=!compare;
 $('compare').innerHTML=compare?icon('box')+'返回展柜':icon('grid')+'四阶同览';
 for(let id of ['viewport','reset','help','bar','rings'])$(id).hidden=compare;
 $('quad').hidden=!compare;$('status').hidden=compare;
 if(!renderer)fallback();
 pick(idx,grade)
}
$('houses').innerHTML=bank.items.filter(x=>x.t===4).map(a=>'<button class="house" data-i="'+a.i+'"><small>'+two(a.i)+'</small><img alt="" src="'+a.thumb+'"><b>'+escapeText(a.short)+'</b></button>').join('');
$('bar').innerHTML=[['shoot','触发'],['reload','换匣'],['reload_empty','空仓'],['sprint','奔跑'],['equip','出场音']].map(([n,l])=>'<button data-name="'+n+'">'+icon(n==='shoot'?'wave':n)+l+'</button>').join('');
$('bar').onclick=e=>{let b=e.target.closest('button');if(b)act(b.dataset.name)};
$('sound').onclick=toggleSound;$('sound').innerHTML=icon('sound');$('reset').innerHTML=icon('reset')+'复位';$('reset').onclick=reset;$('chain').onclick=listen;
$('compare').onclick=mode;$('compare').innerHTML=icon('grid')+'四阶同览';
for(let id of ['houses','tiers','quad'])$(id).onclick=e=>{let b=e.target.closest('button');if(!b)return;stop();pick(+b.dataset.i||idx,+b.dataset.t||grade);if(id==='quad')playSound('S')};
const port=$('viewport');let drag=null;
port.onpointerdown=e=>{port.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,rot,pitch]};
port.onpointermove=e=>{if(drag){rot=drag[2]-(e.clientX-drag[0])*.008;pitch=Math.max(-1.5,Math.min(1.5,drag[3]+(e.clientY-drag[1])*.008));dirty=true}};
port.onlostpointercapture=()=>drag=null;port.ondblclick=reset;
port.onwheel=e=>{e.preventDefault();zoom=Math.max(.58,Math.min(2.6,zoom*Math.exp(-e.deltaY*.001)));dirty=true};
window.addEventListener('keydown',e=>{
 if(e.altKey||e.ctrlKey||e.metaKey)return;
 if(e.key==='Escape'&&compare)mode();
 if(e.key===' '){e.preventDefault();act('shoot')}
 if(['ArrowLeft','ArrowRight'].includes(e.key)){stop();pick((idx-1+(e.key==='ArrowLeft'?count-1:1))%count+1,grade)}
 if(/^[1-4]$/.test(e.key)){stop();pick(idx,+e.key)}
});
new ResizeObserver(resize).observe(port);
init();stop();pick(1,4);requestAnimationFrame(tick);
