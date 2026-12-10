"""Motion design 3D vertical (10/12, créateur : « des effets dans l'ère du temps : relief, formes, liquide, verre… pas du
PowerPoint de 2018 »).

Vraies scènes three.js (matières physiques : verre qui réfracte, reflets de studio, profondeur, caméra qui bouge),
rendues image par image par HyperFrames, en 1080×1920, aux couleurs de la chaîne. Tout est local (three, GSAP, police) :
aucune dépendance réseau au rendu.

    {"motion": {"modele": "verre", "texte": "54 BUTS", "fort": "54", "sous_texte": "en une saison"}}
    {"motion": {"modele": "score3d", "gauche": "PSG", "droite": "OM", "score_gauche": 3, "score_droite": 1, "titre": "LIGUE 1"}}
    {"motion": {"modele": "podium3d", "valeurs": [["Mbappé", 44], ["Haaland", 38], ["Kane", 36]], "titre": "BUTS EN 2026"}}
    {"motion": {"modele": "liquide", "valeur": 87, "unite": "%", "texte": "de possession"}}

Inspiré des blocs glass-hero et extruded-logo du catalogue HyperFrames (Apache-2.0), réécrits pour le vertical."""
import json, shutil, subprocess
from pathlib import Path

MODELES = ("verre", "score3d", "podium3d", "liquide")

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1920">
<script src="gsap.min.js"></script>
<style>@font-face{font-family:T;src:url(police.otf)}
html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:__FOND__}
#root{position:relative;width:1080px;height:1920px;overflow:hidden;background:__FOND__}
#c{position:absolute;inset:0;width:1080px;height:1920px;display:block}</style></head>
<body><div id="root" data-composition-id="m3d" data-start="0" data-duration="__DUREE__" data-width="1080" data-height="1920">
<canvas id="c" class="clip" data-start="0" data-duration="__DUREE__" data-track-index="1"></canvas></div>
<script>
(function(){
  var D=__DUREE__, clock={t:0}, S={duree:D, clock:clock, rendre:null};
  window.__m3d=S; window.__hf=window.__hf||{}; window.__hf.buildReady=window.__hf.buildReady||{};
  window.__hf.buildReady["m3d"]=new Promise(function(ok){S.pret=ok;});
  var tl=gsap.timeline({paused:true});
  tl.to(clock,{t:D,duration:D,ease:"none",onUpdate:function(){ if(S.rendre) S.rendre(clock.t); }});
  window.__timelines=window.__timelines||{}; window.__timelines["m3d"]=tl;
})();
</script>
<script type="module">
import * as THREE from "./three.module.js";
const S=window.__m3d, P=__PARAMS__, ACC="__ACCENT__", FOND="__FOND__", D=S.duree, W=1080, H=1920;
const cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x));
const sortie=x=>1-Math.pow(1-cl(x),3);                       // décélère
const ressort=x=>{x=cl(x);return 1-Math.exp(-6.5*x)*Math.cos(9.5*x);};   // dépasse puis se pose
const lisse=x=>{x=cl(x);return x*x*(3-2*x);};
try{ const f=new FontFace("T","url(police.otf)"); document.fonts.add(await f.load()); }catch(e){}

const R=new THREE.WebGLRenderer({canvas:document.getElementById("c"),antialias:true,preserveDrawingBuffer:true});
R.setPixelRatio(1); R.setSize(W,H,false); R.outputColorSpace=THREE.SRGBColorSpace;
R.toneMapping=THREE.ACESFilmicToneMapping; R.toneMappingExposure=1.08;
const scene=new THREE.Scene();
const cam=new THREE.PerspectiveCamera(30,W/H,0.1,100); cam.position.set(0,0,16);
// studio de reflets : une grande boîte à lumière en haut, deux bandes sur les côtés dont une à la couleur de la chaîne
{ const st=new THREE.Scene(); st.background=new THREE.Color(0.05,0.05,0.06);
  const boite=(w,h,x,y,z,c)=>{const m=new THREE.Mesh(new THREE.PlaneGeometry(w,h),new THREE.MeshBasicMaterial({color:c,side:THREE.DoubleSide}));m.position.set(x,y,z);m.lookAt(0,0,0);st.add(m);};
  boite(9,3.5,-1,7,3,new THREE.Color(3,3,3)); boite(1.4,10,-8,0,-1,new THREE.Color(4,4,4));
  boite(1.6,10,8,1,-1,new THREE.Color(ACC).multiplyScalar(5)); boite(6,2,0,-7,4,new THREE.Color(ACC).multiplyScalar(1.6));
  scene.environment=new THREE.PMREMGenerator(R).fromScene(st,0.03).texture; }
const cle=new THREE.DirectionalLight(0xffffff,2.2); cle.position.set(-4,6,8); scene.add(cle);
const contre=new THREE.PointLight(new THREE.Color(ACC),60,40); contre.position.set(5,-3,5); scene.add(contre);

// fond : dégradé sombre de la chaîne + deux halos de couleur qui dérivent (le verre les réfracte)
const toile=document.createElement("canvas"); toile.width=W; toile.height=H; const g=toile.getContext("2d");
const texFond=new THREE.CanvasTexture(toile); texFond.colorSpace=THREE.SRGBColorSpace;
const hFond=2*Math.tan(THREE.MathUtils.degToRad(15))*20;
const fond=new THREE.Mesh(new THREE.PlaneGeometry(hFond*W/H,hFond),new THREE.MeshBasicMaterial({map:texFond,toneMapped:false}));
fond.position.z=-4; scene.add(fond);
function rgba(hex,a){const c=new THREE.Color(hex);return `rgba(${Math.round(c.r*255)},${Math.round(c.g*255)},${Math.round(c.b*255)},${a})`;}
function peindreFond(t,dessus){
  g.fillStyle=FOND; g.fillRect(0,0,W,H);
  const halo=(x,y,r,a)=>{const d=g.createRadialGradient(x,y,0,x,y,r);d.addColorStop(0,rgba(ACC,a));d.addColorStop(1,rgba(ACC,0));g.fillStyle=d;g.fillRect(0,0,W,H);};
  halo(W*(0.22+0.08*Math.sin(t*0.5)),H*(0.2+0.04*Math.cos(t*0.4)),760,0.42);
  halo(W*(0.82+0.06*Math.cos(t*0.45)),H*(0.82+0.05*Math.sin(t*0.6)),820,0.30);
  g.strokeStyle="rgba(255,255,255,0.045)"; g.lineWidth=2;                      // fine trame en perspective, donne l'échelle
  for(let i=0;i<=12;i++){const y=H*0.5+Math.pow(i/12,2.2)*H*0.5; g.beginPath(); g.moveTo(0,y); g.lineTo(W,y); g.stroke();}
  for(let i=-8;i<=8;i++){g.beginPath(); g.moveTo(W/2+i*40,H*0.5); g.lineTo(W/2+i*190,H); g.stroke();}
  if(dessus) dessus(g,t);
  const v=g.createRadialGradient(W/2,H/2,H*0.25,W/2,H/2,H*0.75); v.addColorStop(0,"rgba(0,0,0,0)"); v.addColorStop(1,"rgba(0,0,0,0.55)");
  g.fillStyle=v; g.fillRect(0,0,W,H); texFond.needsUpdate=true;
}
// un panneau de texte net (toile → plan), jamais passé par le ton de la scène
function panneau(l,h,px=256){const c=document.createElement("canvas");c.width=Math.round(l*px);c.height=Math.round(h*px);
  const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.anisotropy=8;
  const m=new THREE.Mesh(new THREE.PlaneGeometry(l,h),new THREE.MeshBasicMaterial({map:t,transparent:true,toneMapped:false,depthWrite:false}));
  m.userData={c,g:c.getContext("2d"),t}; return m;}
function ajuste(g2,txt,graisse,taille,largeur){g2.font=`${graisse} ${taille}px T, system-ui, sans-serif`;
  while(g2.measureText(txt).width>largeur&&taille>20){taille-=4;g2.font=`${graisse} ${taille}px T, system-ui, sans-serif`;} return taille;}
function dalle(l,h,ep,r){const s=new THREE.Shape(),x=-l/2,y=-h/2;s.moveTo(x+r,y);s.lineTo(x+l-r,y);s.quadraticCurveTo(x+l,y,x+l,y+r);
  s.lineTo(x+l,y+h-r);s.quadraticCurveTo(x+l,y+h,x+l-r,y+h);s.lineTo(x+r,y+h);s.quadraticCurveTo(x,y+h,x,y+h-r);s.lineTo(x,y+r);s.quadraticCurveTo(x,y,x+r,y);
  const geo=new THREE.ExtrudeGeometry(s,{depth:ep,bevelEnabled:true,bevelThickness:0.06,bevelSize:0.06,bevelSegments:6,curveSegments:24});geo.translate(0,0,-ep/2);return geo;}
const verre=(o={})=>new THREE.MeshPhysicalMaterial(Object.assign({color:0xffffff,transmission:1,thickness:0.7,ior:1.32,roughness:0.04,metalness:0,
  dispersion:0.7,attenuationColor:new THREE.Color(ACC).lerp(new THREE.Color(0xffffff),0.72),attenuationDistance:2.4,specularIntensity:1,clearcoat:1,clearcoatRoughness:0.04},o));
const laque=(c,o={})=>new THREE.MeshPhysicalMaterial(Object.assign({color:c,roughness:0.22,metalness:0.15,clearcoat:1,clearcoatRoughness:0.08},o));

__SCENE__

S.rendre(S.clock.t); S.pret();
</script></body></html>"""

# ── titre derrière un verre : les mots montent un par un, une lentille de verre passe devant et les déforme ──────────
VERRE = """
const lignes=String(P.texte||"").toUpperCase().split("\\n").slice(0,4), fort=String(P.fort||"").toUpperCase();
function dessus(g,t){
  const n=lignes.length, haut=Math.min(330,1180/n); let y0=H*0.44-(n-1)*haut*0.5;
  lignes.forEach((l,i)=>{ const a=sortie((t-0.12-i*0.13)/0.45), taille=ajuste(g,l,900,haut*0.98,W*0.9);
    g.save(); g.globalAlpha=a; g.textAlign="center"; g.textBaseline="middle";
    const y=y0+i*haut+(1-a)*90;
    if(fort&&l.includes(fort)){ g.shadowColor=rgba(ACC,0.9); g.shadowBlur=60; g.fillStyle=ACC; } else g.fillStyle="#f6f3ec";
    g.fillText(l,W/2,y); g.restore(); });
  if(P.sous_texte){ const a=sortie((t-0.75)/0.5); g.save(); g.globalAlpha=a*0.86; g.textAlign="center"; g.fillStyle="#ffffff";
    ajuste(g,String(P.sous_texte),700,64,W*0.84); g.fillText(String(P.sous_texte),W/2,y0+n*haut+40+(1-a)*30); g.restore(); }
}
const anneau=P.forme==="anneau";
const geo=anneau?new THREE.TorusGeometry(1.5,0.52,96,220):(()=>{const s=new THREE.SphereGeometry(1.9,128,64);s.scale(1,1,0.42);return s;})();
const objet=new THREE.Mesh(geo,verre()); scene.add(objet);
S.rendre=t=>{
  peindreFond(t,dessus);
  const m=sortie(t/1.5), p=lisse(t/D);
  objet.position.set(Math.sin(t*0.9+0.4)*1.25, -6.2*(1-m)+1.9-3.2*p+Math.sin(t*1.3)*0.08, 2.2);   // monte, puis balaie les lignes de haut en bas
  objet.scale.setScalar(0.72+0.2*m);
  objet.rotation.set(anneau?0.5+t*0.32:Math.sin(t*0.8)*0.4, anneau?t*0.5:Math.sin(t*0.6)*0.55+0.2, anneau?0.2+t*0.1:0);
  cam.position.set(Math.sin(t*0.35)*0.5,0,16-0.9*p); cam.lookAt(0,0,0);
  R.render(scene,cam);
};
"""

# ── score : deux dalles de verre dépoli en relief, les chiffres comptent, la gagnante prend la lumière de la chaîne ──
SCORE3D = """
const eq=[{n:String(P.gauche||""),s:Number(P.score_gauche)||0},{n:String(P.droite||""),s:Number(P.score_droite)||0}];
const gagne=eq[0].s===eq[1].s?-1:(eq[0].s>eq[1].s?0:1);
const cartes=eq.map((e,i)=>{ const grp=new THREE.Group();
  const corps=new THREE.Mesh(dalle(5.6,2.5,0.5,0.5),verre({roughness:0.2,thickness:1.1,dispersion:0.25,attenuationDistance:1.6})); grp.add(corps);
  const lis=new THREE.Mesh(dalle(0.16,1.9,0.56,0.08),new THREE.MeshStandardMaterial({color:ACC,emissive:new THREE.Color(ACC),emissiveIntensity:i===gagne?2.4:0.25,roughness:0.3}));
  lis.position.x=-2.55; grp.add(lis);
  const txt=panneau(5.2,2.2); txt.position.z=0.34; grp.add(txt); grp.userData={txt,e,i}; scene.add(grp); return grp; });
const puce=panneau(5.4,0.8); puce.position.set(0,4.35,0.6); scene.add(puce);
const contreVS=panneau(1.5,1.0); contreVS.position.set(0,0,1.4); scene.add(contreVS);
function ecrire(grp,val,pop){ const {c,g,t}=grp.userData.txt.userData, e=grp.userData.e; g.clearRect(0,0,c.width,c.height);
  g.textBaseline="middle"; g.textAlign="left"; g.fillStyle="#ffffff"; g.shadowColor="rgba(0,0,0,0.55)"; g.shadowBlur=18;
  ajuste(g,e.n.toUpperCase(),900,210,c.width*0.56); g.fillText(e.n.toUpperCase(),c.width*0.09,c.height*0.52);
  g.textAlign="center"; g.fillStyle=grp.userData.i===gagne?ACC:"#ffffff"; if(grp.userData.i===gagne){g.shadowColor=rgba(ACC,0.9);g.shadowBlur=50;}
  g.save(); g.translate(c.width*0.83,c.height*0.52); g.scale(pop,pop); g.font="900 400px T, system-ui, sans-serif"; g.fillText(String(val),0,0); g.restore(); t.needsUpdate=true; }
{ const {c,g,t}=puce.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle="rgba(255,255,255,0.10)";
  g.beginPath(); g.roundRect(c.width*0.12,c.height*0.1,c.width*0.76,c.height*0.8,c.height*0.4); g.fill();
  g.fillStyle="#ffffff"; ajuste(g,String(P.titre||"SCORE").toUpperCase(),800,110,c.width*0.66); g.fillText(String(P.titre||"SCORE").toUpperCase(),c.width/2,c.height*0.54); t.needsUpdate=true; }
{ const {c,g,t}=contreVS.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=ACC; g.beginPath(); g.arc(c.width/2,c.height/2,c.height*0.44,0,7); g.fill();
  g.fillStyle="#0b0b10"; g.font="900 120px T, system-ui, sans-serif"; g.fillText(String(P.entre||"–"),c.width/2,c.height*0.5); t.needsUpdate=true; }
S.rendre=t=>{
  peindreFond(t);
  cartes.forEach((grp,i)=>{ const a=ressort((t-0.1-i*0.16)/0.9), cote=i?1:-1;
    grp.position.set(cote*9*(1-a), (i?-1.75:1.75)+Math.sin(t*1.1+i*2)*0.07, 0.8*(1-a));
    grp.rotation.set(Math.sin(t*0.7+i)*0.04, cote*(0.95*(1-a))+Math.sin(t*0.5+i*1.7)*0.10-0.06*cote, cote*0.03);
    const k=sortie((t-0.75-i*0.12)/0.9), val=Math.round(grp.userData.e.s*k), pop=1+0.28*Math.exp(-7*Math.max(0,t-1.65-i*0.12))*(t>1.65+i*0.12?1:0);
    ecrire(grp,val,pop); });
  const b=ressort((t-0.45)/0.7); contreVS.scale.setScalar(Math.max(0.001,b)); contreVS.rotation.z=(1-b)*1.2;
  puce.position.y=4.35+(1-sortie(t/0.6))*1.6; puce.material.opacity=sortie(t/0.6);
  contre.position.set(5*Math.cos(t*0.8),gagne===1?-2.5:2.5,5);
  cam.position.set(Math.sin(t*0.4)*1.1,0.3,16.5-1.2*lisse(t/D)); cam.lookAt(0,0,0);
  R.render(scene,cam);
};
"""

# ── classement : colonnes laquées qui poussent sur un sol qui reflète, la première à la couleur de la chaîne ───────
PODIUM3D = """
const V=(P.valeurs||[]).slice(0,5).map(x=>({n:String(x[0]),v:Number(x[1])||0})), maxi=Math.max(1,...V.map(x=>x.v)), n=V.length;
const l=Math.min(1.7,6.4/n), pas=l+0.42, x0=-(n-1)*pas/2, sol=-3.4, hMax=6.0;
const plancher=new THREE.Mesh(new THREE.PlaneGeometry(40,40),new THREE.MeshStandardMaterial({color:new THREE.Color(FOND).multiplyScalar(1.6),roughness:0.28,metalness:0.75}));
plancher.rotation.x=-Math.PI/2; plancher.position.y=sol; scene.add(plancher);
const cols=V.map((e,i)=>{ const premier=e.v===maxi, grp=new THREE.Group();
  const corps=new THREE.Mesh(dalle(l,1,l*0.8,0.16),premier?laque(new THREE.Color(ACC),{emissive:new THREE.Color(ACC),emissiveIntensity:0.35}):verre({roughness:0.12,thickness:1.4,dispersion:0.3}));
  grp.add(corps); const val=panneau(2.4,1.0); grp.add(val); const nom=panneau(2.4,0.62); grp.add(nom);
  grp.position.x=x0+i*pas; grp.userData={corps,val,nom,e,premier}; scene.add(grp);
  { const {c,g,t}=nom.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle="#ffffff"; g.shadowColor="rgba(0,0,0,0.7)"; g.shadowBlur=14;
    ajuste(g,e.n.toUpperCase(),800,96,c.width*0.94); g.fillText(e.n.toUpperCase(),c.width/2,c.height/2); t.needsUpdate=true; }
  return grp; });
const tete=panneau(6.4,1.0); tete.position.set(0,5.4,0); scene.add(tete);
{ const {c,g,t}=tete.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle="#ffffff"; ajuste(g,String(P.titre||"").toUpperCase(),900,150,c.width*0.94);
  g.fillText(String(P.titre||"").toUpperCase(),c.width/2,c.height/2); t.needsUpdate=true; }
S.rendre=t=>{
  peindreFond(t);
  cols.forEach((grp,i)=>{ const {corps,val,nom,e,premier}=grp.userData, a=ressort((t-0.25-i*0.14)/1.0), h=Math.max(0.05,hMax*e.v/maxi*a);
    corps.scale.set(1,h,1); corps.position.y=sol+h/2; nom.position.set(0,sol-0.5,l*0.5); val.position.set(0,sol+h+0.62,0);
    const k=sortie((t-0.25-i*0.14)/1.1), {c,g,t:tx}=val.userData; g.clearRect(0,0,c.width,c.height); g.textAlign="center"; g.textBaseline="middle";
    g.fillStyle=premier?ACC:"#ffffff"; g.shadowColor=premier?rgba(ACC,0.9):"rgba(0,0,0,0.6)"; g.shadowBlur=premier?40:14;
    g.font="900 190px T, system-ui, sans-serif"; g.fillText(String(Math.round(e.v*k))+(P.unite||""),c.width/2,c.height/2); tx.needsUpdate=true; });
  tete.material.opacity=sortie(t/0.6); tete.position.y=5.4+(1-sortie(t/0.6))*1.2;
  const p=lisse(t/D); cam.position.set(-2.6+5.2*p,1.2,17.5-1.5*p); cam.lookAt(0,0.6,0);
  R.render(scene,cam);
};
"""

# ── jauge liquide : une capsule de verre qui se remplit d'un liquide lumineux, le chiffre compte à côté ────────────
LIQUIDE = """
R.localClippingEnabled=true;
const cible=cl((Number(P.valeur)||0)/(Number(P.maxi)||100)), bas=-2.9, haut=2.9, ray=1.35;
const plan=new THREE.Plane(new THREE.Vector3(0,-1,0),0);
const tube=new THREE.Mesh(new THREE.CapsuleGeometry(ray+0.16,haut-bas-2*ray,24,64),verre({roughness:0.02,thickness:0.35,dispersion:0.4,attenuationDistance:8})); scene.add(tube);
const liq=new THREE.Mesh(new THREE.CapsuleGeometry(ray,haut-bas-2*ray,24,64),new THREE.MeshPhysicalMaterial({color:new THREE.Color(ACC),emissive:new THREE.Color(ACC),emissiveIntensity:0.55,roughness:0.15,clearcoat:1,clippingPlanes:[plan],side:THREE.DoubleSide})); scene.add(liq);
const surface=new THREE.Mesh(new THREE.CircleGeometry(ray,64),new THREE.MeshPhysicalMaterial({color:new THREE.Color(ACC).lerp(new THREE.Color(0xffffff),0.35),emissive:new THREE.Color(ACC),emissiveIntensity:0.9,roughness:0.1,side:THREE.DoubleSide})); scene.add(surface);
const bulles=[...Array(14)].map((_,i)=>{const m=new THREE.Mesh(new THREE.SphereGeometry(0.05+0.06*((i*37)%7)/7,16,16),new THREE.MeshBasicMaterial({color:0xffffff,transparent:true,opacity:0.55,clippingPlanes:[plan]}));scene.add(m);return m;});
const groupe=new THREE.Group(); [tube,liq,surface,...bulles].forEach(m=>groupe.add(m)); scene.add(groupe); groupe.position.set(0,1.3,0);
const chiffre=panneau(7.0,2.4); chiffre.position.set(0,-3.5,1); scene.add(chiffre);
const legende=panneau(7.0,0.9); legende.position.set(0,-5.0,1); scene.add(legende);
{ const {c,g,t}=legende.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle="#ffffff"; ajuste(g,String(P.texte||"").toUpperCase(),800,130,c.width*0.94);
  g.fillText(String(P.texte||"").toUpperCase(),c.width/2,c.height/2); t.needsUpdate=true; }
S.rendre=t=>{
  peindreFond(t);
  const k=sortie((t-0.3)/(Math.min(2.2,D*0.6))), niv=bas+(haut-bas)*cible*k, vague=Math.exp(-1.2*Math.max(0,t-0.3))*0.22;
  const incl=Math.sin(t*5.2)*vague;                                   // le liquide ballotte puis se calme
  const nrm=new THREE.Vector3(Math.sin(incl),-Math.cos(incl),0); plan.setFromNormalAndCoplanarPoint(nrm,new THREE.Vector3(0,niv+groupe.position.y,0));
  surface.position.set(0,niv,0); surface.rotation.set(-Math.PI/2,0,0); surface.rotateOnWorldAxis(new THREE.Vector3(0,0,1),incl);
  bulles.forEach((b,i)=>{const u=((t*0.5+i*0.173)%1); b.position.set(Math.sin(i*2.4+t)*ray*0.6,bas+0.2+u*(niv-bas),Math.cos(i*1.7)*ray*0.5);});
  groupe.rotation.set(0.05,Math.sin(t*0.6)*0.22,Math.sin(t*0.9)*0.03); groupe.position.y=1.3+(1-ressort(t/0.9))*-7;
  const {c,g,t:tx}=chiffre.userData; g.clearRect(0,0,c.width,c.height); g.textAlign="center"; g.textBaseline="middle"; g.fillStyle="#ffffff";
  g.shadowColor=rgba(ACC,0.9); g.shadowBlur=60; g.font="900 520px T, system-ui, sans-serif";
  g.fillText(String(Math.round((Number(P.valeur)||0)*k))+String(P.unite??"%"),c.width/2,c.height*0.52); tx.needsUpdate=true;
  legende.material.opacity=sortie((t-0.6)/0.5);
  cam.position.set(Math.sin(t*0.4)*0.9,0.2,17-1.0*lisse(t/D)); cam.lookAt(0,0,0);
  R.render(scene,cam);
};
"""

SCENES = {"verre": VERRE, "score3d": SCORE3D, "podium3d": PODIUM3D, "liquide": LIQUIDE}


def manque(m):
    """Ce qui manque au plan pour être montrable ('' si complet)."""
    m = m or {}; nom = m.get("modele")
    def nombre(x):
        try: float(x); return True
        except (TypeError, ValueError): return False
    if nom == "verre": return "" if str(m.get("texte") or "").strip() else "verre sans « texte »"
    if nom == "score3d":
        ok = str(m.get("gauche") or "").strip() and str(m.get("droite") or "").strip() and nombre(m.get("score_gauche")) and nombre(m.get("score_droite"))
        return "" if ok else "score3d sans « gauche », « droite », « score_gauche », « score_droite »"
    if nom == "podium3d":
        v = m.get("valeurs")
        ok = isinstance(v, list) and len(v) >= 2 and all(isinstance(x, (list, tuple)) and len(x) == 2 and str(x[0]).strip() and nombre(x[1]) for x in v)
        return "" if ok else "podium3d sans « valeurs » [[nom, nombre], …] (2 à 5)"
    if nom == "liquide": return "" if nombre(m.get("valeur")) else "liquide sans « valeur » chiffrée"
    return ""


def _lignes(texte, maxi=11):
    """Coupe un titre en lignes courtes (le vertical veut des mots énormes empilés, pas une ligne minuscule)."""
    if "\n" in texte: return texte
    lignes, cur = [], ""
    for mot in str(texte).split():
        if cur and len(cur) + 1 + len(mot) > maxi: lignes.append(cur); cur = mot
        else: cur = (cur + " " + mot).strip()
    if cur: lignes.append(cur)
    return "\n".join(lignes[:4])


def page(m, duree, couleur="#ff375f", fond="#0b0b10"):
    p = {k: v for k, v in m.items() if k != "modele"}
    if m["modele"] == "verre": p["texte"] = _lignes(str(p.get("texte") or ""))
    return (PAGE.replace("__SCENE__", SCENES[m["modele"]]).replace("__PARAMS__", json.dumps(p, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__ACCENT__", couleur).replace("__FOND__", fond).replace("__DUREE__", f"{float(duree):.2f}"))


def rendre(m, duree, sortie, couleur="#ff375f", fond="#0b0b10"):
    """Rend le plan 3D en mp4 vertical. → chemin, ou None (le plan retombe alors sur son clip)."""
    from .habillage_html import outil, ICI
    outils = outil()
    if outils is None or (m or {}).get("modele") not in MODELES: return None
    if manque(m):
        print("  plan 3D incomplet, non rendu :", manque(m), flush=True); return None
    nm = outils / "node_modules"
    if not (nm / "three/build/three.module.js").exists():
        print("  plan 3D : three.js absent de l'habillage", flush=True); return None
    projet = Path(sortie).resolve().parent / f"motion3d_{Path(sortie).stem}"; shutil.rmtree(projet, ignore_errors=True); projet.mkdir(parents=True)
    shutil.copy(nm / "gsap/dist/gsap.min.js", projet / "gsap.min.js")
    for f in ("three.module.js", "three.core.js"): shutil.copy(nm / "three/build" / f, projet / f)
    police = next(iter(sorted((ICI / "polices").glob("InterDisplay-Black.otf"))), None) or next(iter(sorted((ICI / "polices").glob("*.ttf"))))
    shutil.copy(police, projet / "police.otf")
    (projet / "index.html").write_text(page(m, duree, couleur, fond))
    try:
        r = subprocess.run([str(nm / ".bin/hyperframes"), "render", str(projet), "-o", str(Path(sortie).resolve()), "-f", "30", "--quiet"],
                           capture_output=True, text=True, cwd=outils, timeout=900)
    except subprocess.TimeoutExpired:
        print("  plan 3D trop long à rendre : abandonné, le plan garde son clip", flush=True); return None
    if r.returncode != 0 or not Path(sortie).exists():
        print("  plan 3D non rendu :", ((r.stdout or "") + (r.stderr or ""))[-300:], flush=True); return None
    return Path(sortie)
