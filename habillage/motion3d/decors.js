// ───────── décors 3D : un vrai lieu derrière le plan (sol, murs, lumières, objets du thème), jamais un aplat ni un flou ─────────
// Tout le décor vit sur la couche 2 : le bot peut ainsi mesurer le cadrage du sujet seul (couche 0) sans être trompé par le décor.
const DEC=new THREE.Group(); scene.add(DEC); let animeDecor=null; const SOL=-6.4;
const dTex=(w,h,fn,rep)=>{const c=document.createElement("canvas");c.width=w;c.height=h;fn(c.getContext("2d"),w,h);const t=new THREE.CanvasTexture(c);t.colorSpace=THREE.SRGBColorSpace;t.anisotropy=8;
  if(rep){t.wrapS=t.wrapT=THREE.RepeatWrapping;t.repeat.set(rep[0],rep[1]);} return t;};
const dMat=o=>new THREE.MeshStandardMaterial(Object.assign({roughness:0.8,metalness:0},o));
const dAdd=(m,x=0,y=0,z=0,par=DEC)=>{m.position.set(x,y,z);par.add(m);return m;};
const dSol=(l,p,m,z=-8)=>{const s=new THREE.Mesh(new THREE.PlaneGeometry(l,p),m);s.rotation.x=-Math.PI/2;return dAdd(s,0,SOL,z);};
const texLueur=dTex(256,256,c=>{const d=c.createRadialGradient(128,128,0,128,128,128);d.addColorStop(0,"rgba(255,255,255,1)");d.addColorStop(0.22,"rgba(255,255,255,0.42)");d.addColorStop(1,"rgba(255,255,255,0)");c.fillStyle=d;c.fillRect(0,0,256,256);});
const dLueur=(coul,t,x,y,z,op=0.8,par=DEC)=>dAdd(new THREE.Mesh(new THREE.PlaneGeometry(t,t),new THREE.MeshBasicMaterial({map:texLueur,color:coul,transparent:true,opacity:op,blending:THREE.AdditiveBlending,depthWrite:false,fog:false})),x,y,z,par);
const dNeon=(coul,k=2.4)=>new THREE.MeshBasicMaterial({color:new THREE.Color(coul).multiplyScalar(k),fog:false});
// cône de lumière visible (pointe à la lampe, s'ouvre vers le bas), comme dans la fumée d'un stade ou d'un bar
const dFaisceau=(coul,h,r,x,y,z,rx=0,rz=0,op=0.06)=>{const g2=new THREE.ConeGeometry(r,h,40,1,true);g2.translate(0,-h/2,0);
  const m=new THREE.Mesh(g2,new THREE.MeshBasicMaterial({color:coul,transparent:true,opacity:op,blending:THREE.AdditiveBlending,depthWrite:false,side:THREE.DoubleSide,fog:false}));m.rotation.set(rx,0,rz);return dAdd(m,x,y,z);};
const dBoite=(l,h,p,m,x,y,z,par=DEC)=>dAdd(new THREE.Mesh(new THREE.BoxGeometry(l,h,p),m),x,y,z,par);
const dCyl=(r1,r2,h,m,x,y,z,par=DEC)=>dAdd(new THREE.Mesh(new THREE.CylinderGeometry(r1,r2,h,32),m),x,y,z,par);
const dBruit=(c,w,h,n,tons)=>{for(let i=0;i<n;i++){c.fillStyle=tons[i%tons.length];const s=1+((i*7)%3);c.fillRect((Math.sin(i*12.9898)*43758.5453%1+1)%1*w,(Math.sin(i*78.233)*12543.123%1+1)%1*h,s,s);}};
const CLAIR=new THREE.Color(ACC).lerp(new THREE.Color(tc("clair",0xffffff)),0.55);

// ── objets en vrai volume, construits pièce par pièce ──
function ballon(r=1){ const t=dTex(1024,512,(c,w,h)=>{c.fillStyle=tc("clair","#f4f4f1");c.fillRect(0,0,w,h);c.fillStyle=tc("encre","#15151a");
    const phi=(1+Math.sqrt(5))/2, V=[[0,1,phi],[0,-1,phi],[0,1,-phi],[0,-1,-phi],[1,phi,0],[-1,phi,0],[1,-phi,0],[-1,-phi,0],[phi,0,1],[phi,0,-1],[-phi,0,1],[-phi,0,-1]];
    V.forEach(v=>{const n=Math.hypot(...v), la=Math.asin(v[1]/n), lo=Math.atan2(v[2],v[0]); const x=(lo/Math.PI+1)/2*w, y=(0.5-la/Math.PI)*h, e=1/Math.max(0.35,Math.cos(la));
      for(const dx of [-w,0,w]){c.beginPath();c.ellipse(x+dx,y,46*e,46,0,0,7);c.fill();}});
    c.strokeStyle=tcA("encre",0.25,"rgba(0,0,0,0.25)");c.lineWidth=3;for(let i=0;i<10;i++){c.beginPath();c.moveTo(i*w/10,0);c.lineTo(i*w/10+60,h);c.stroke();}});
  return new THREE.Mesh(new THREE.SphereGeometry(r,48,32),new THREE.MeshPhysicalMaterial({map:t,roughness:0.35,clearcoat:0.6,clearcoatRoughness:0.25})); }
function trophee(){ const g2=new THREE.Group(), or=new THREE.MeshPhysicalMaterial({color:tc("accent",0xffc44d),metalness:1,roughness:0.18});
  const pts=[[0.01,0],[0.75,0],[0.8,0.12],[0.3,0.3],[0.16,0.6],[0.16,1.15],[0.34,1.35],[0.95,2.0],[1.12,2.9],[1.06,2.95],[0.9,2.2],[0.01,1.6]].map(p=>new THREE.Vector2(p[0],p[1]));
  g2.add(new THREE.Mesh(new THREE.LatheGeometry(pts,48),or));
  for(const s of [-1,1]){const a=new THREE.Mesh(new THREE.TorusGeometry(0.42,0.07,12,32,Math.PI*1.2),or);a.position.set(s*1.02,2.35,0);a.rotation.z=s>0?-Math.PI*0.6:Math.PI*0.4+Math.PI;g2.add(a);}
  const socle=new THREE.Mesh(new THREE.BoxGeometry(1.5,0.5,1.5),dMat({color:tc("encre",0x15151a),roughness:0.4}));socle.position.y=-0.25;g2.add(socle); return g2; }
function burger(){ const g2=new THREE.Group(), pain=dMat({color:tc("accent",0xd9953f),roughness:0.55}), p=(geo,m,y,sy=1)=>{const o=new THREE.Mesh(geo,m);o.position.y=y;o.scale.y=sy;g2.add(o);return o;};
  p(new THREE.SphereGeometry(1,40,20),pain,0.34,0.36); p(new THREE.CylinderGeometry(1.04,1.04,0.3,40),dMat({color:tc("encre",0x4a2412),roughness:0.9}),0.76);
  const f=p(new THREE.BoxGeometry(1.8,0.07,1.8),dMat({color:tc("accent",0xffc21a),roughness:0.4}),0.95);f.rotation.y=0.6;
  p(new THREE.CylinderGeometry(0.94,0.94,0.14,40),dMat({color:tc("accent",0xd8322b),roughness:0.4}),1.06);
  const s=p(new THREE.TorusGeometry(0.96,0.15,10,14),dMat({color:tc("bandeau",0x57b53a),roughness:0.7,flatShading:true}),1.2);s.rotation.x=Math.PI/2;
  p(new THREE.SphereGeometry(1.06,40,20,0,Math.PI*2,0,Math.PI/2),pain,1.26,0.82);
  for(let i=0;i<16;i++){const a=i*2.4, r=0.25+0.6*((i*37)%10)/10, y=1.26+0.82*Math.sqrt(Math.max(0,1.06*1.06-r*r));const g3=new THREE.Mesh(new THREE.SphereGeometry(0.06,8,6),dMat({color:tc("clair",0xf6e3b0)}));g3.scale.set(1,0.5,1.6);g3.position.set(Math.cos(a)*r,y,Math.sin(a)*r);g3.rotation.y=-a;g2.add(g3);}
  return g2; }
function frites(){ const g2=new THREE.Group(); dBoite(1.1,1.2,0.55,dMat({color:tc("accent",0xd8322b),roughness:0.5}),0,0.6,0,g2);
  for(let i=0;i<11;i++){const b=dBoite(0.13,1.3,0.13,dMat({color:tc("bandeau",0xffd24a),roughness:0.6}),-0.42+(i%6)*0.17,1.35+((i*7)%4)*0.09,i<6?0.1:-0.12,g2);b.rotation.z=(i%6-2.5)*0.07;} return g2; }
function gobelet(){ const g2=new THREE.Group(); dCyl(0.5,0.37,1.5,dMat({color:tc("clair",0xffffff),roughness:0.4}),0,0.75,0,g2); dCyl(0.47,0.42,0.5,dMat({color:ACC,roughness:0.4}),0,0.8,0,g2);
  dCyl(0.53,0.53,0.08,dMat({color:tc("clair",0xeeeeee)}),0,1.54,0,g2); const p=dCyl(0.045,0.045,1.0,dMat({color:tc("accent",0xd8322b)}),0.12,1.95,0,g2);p.rotation.z=-0.18; return g2; }
function borne(){ const g2=new THREE.Group(), corps=dMat({color:tc("encre",0x17112e),roughness:0.5,metalness:0.2});
  dBoite(2.2,4.6,1.9,corps,0,2.3,0,g2); dBoite(2.3,0.8,2.0,dNeon(ACC,1.6),0,5.0,0,g2);
  const ecr=dTex(128,112,(c,w,h)=>{c.fillStyle=tc("encre","#05060f");c.fillRect(0,0,w,h);const cs=[tc("bandeau","#2ee6ff"),ACC,tc("bandeau","#ffe14a"),tc("bandeau","#7cff6b")];
    for(let l=0;l<4;l++)for(let k=0;k<7;k++){c.fillStyle=cs[l];c.fillRect(12+k*15,10+l*13,9,7);} c.fillStyle=tc("clair","#ffffff");c.fillRect(58,96,12,6);c.fillRect(63,70,2,8);}); ecr.magFilter=THREE.NearestFilter;
  const e=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(1.8,1.5),new THREE.MeshBasicMaterial({map:ecr,fog:false})),0,3.55,0.96,g2);e.rotation.x=-0.12;
  const pup=dBoite(2.2,0.18,0.9,corps,0,2.5,1.2,g2);pup.rotation.x=0.3; dCyl(0.04,0.04,0.4,dMat({color:tc("clair",0xcccccc),metalness:1,roughness:0.2}),-0.5,2.8,1.2,g2);
  dAdd(new THREE.Mesh(new THREE.SphereGeometry(0.13,16,12),dMat({color:tc("accent",0xff3344),roughness:0.3})),-0.5,3.03,1.2,g2);
  for(let i=0;i<3;i++) dCyl(0.1,0.1,0.06,dNeon([tc("bandeau","#2ee6ff"),tc("bandeau","#ffe14a"),ACC][i],1.5),0.2+i*0.3,2.68+i*0.02,1.25,g2);
  for(const s of [-1,1]) dBoite(0.05,4.4,0.08,dNeon(tc("bandeau","#2ee6ff"),1.8),s*1.11,2.3,0.9,g2); return g2; }

// 12/12 (leçon decor-selon-le-sport) : « Multisport » contient « sport » → la pelouse de foot, son but et son ballon sortaient
// derrière une histoire de F1, de boxe ou de basket (vidéos WTF Club jetées par le contrôle IA). Le stade garde ses tribunes et
// ses projecteurs ; le sol, l'équipement du fond et la balle suivent le sport du sujet (P.__sport), sinon une arène neutre.
function solSport(SP){
  const L=c=>{c.strokeStyle=tcA("clair",0.94,"rgba(255,255,255,0.94)");c.lineWidth=8;};
  if(SP==="foot"||SP==="ovale") return {map:dTex(1024,768,(c,w,h)=>{for(let i=0;i<12;i++){c.fillStyle=i%2?tc("bandeau","#1d7a34"):tc("bandeau","#2a9444");c.fillRect(0,i*h/12,w,h/12+1);}
      dBruit(c,w,h,5000,[tcA("clair",0.05,"rgba(255,255,255,0.05)"),tcA("encre",0.08,"rgba(0,0,0,0.08)")]); L(c); c.beginPath();c.moveTo(0,36);c.lineTo(w,36);c.stroke();
      if(SP==="foot"){c.strokeRect(w/2-330,36,660,290);c.strokeRect(w/2-150,36,300,115);c.beginPath();c.arc(w/2,236,150,Math.PI*0.2,Math.PI*0.8);c.stroke();
        c.beginPath();c.arc(w/2,236,7,0,7);c.fillStyle=tc("clair","#fff");c.fill();}
      else for(let k=1;k<8;k++){c.lineWidth=k%2?3:6;c.beginPath();c.moveTo(0,36+k*92);c.lineTo(w,36+k*92);c.stroke();}}),roughness:0.95};
  if(SP==="basket") return {map:dTex(1024,768,(c,w,h)=>{const bois=[tc("accent","#c98a4f"),tc("accent","#b8773d"),tc("accent","#d49b60"),tc("accent","#bf8047")];for(let i=0;i<32;i++){c.fillStyle=bois[(i*7)%4];c.fillRect(i*w/32,0,w/32+1,h);}
      dBruit(c,w,h,9000,[tcA("encre",0.10,"rgba(80,40,10,0.10)"),tcA("clair",0.08,"rgba(255,230,190,0.08)")]); c.strokeStyle=tcA("encre",0.18,"rgba(0,0,0,0.18)");c.lineWidth=1;for(let i=0;i<32;i++){c.beginPath();c.moveTo(i*w/32,0);c.lineTo(i*w/32,h);c.stroke();}
      c.globalAlpha=0.6;c.fillStyle=ACC;c.fillRect(w/2-150,36,300,250);c.globalAlpha=1;
      L(c);c.beginPath();c.moveTo(0,36);c.lineTo(w,36);c.stroke();c.strokeRect(w/2-150,36,300,250);c.beginPath();c.arc(w/2,286,110,0,Math.PI);c.stroke();
      c.beginPath();c.arc(w/2,60,420,Math.PI*0.06,Math.PI*0.94);c.stroke();}),roughness:0.4,metalness:0.05};
  if(SP==="tennis") return {map:dTex(1024,768,(c,w,h)=>{c.fillStyle=tc("bandeau","#3c7a52");c.fillRect(0,0,w,h);c.fillStyle=tc("bandeau","#2d5ea8");c.fillRect(w/2-300,36,600,h);
      dBruit(c,w,h,6000,[tcA("clair",0.05,"rgba(255,255,255,0.05)"),tcA("encre",0.07,"rgba(0,0,0,0.07)")]); L(c);c.strokeRect(w/2-300,36,600,h+20);
      c.beginPath();for(const x of [w/2-230,w/2+230]){c.moveTo(x,36);c.lineTo(x,h);} c.moveTo(w/2-230,126);c.lineTo(w/2+230,126);c.moveTo(w/2-230,306);c.lineTo(w/2+230,306);
      c.moveTo(w/2,126);c.lineTo(w/2,306);c.stroke();}),roughness:0.7};
  if(SP==="boxe") return {map:dTex(1024,768,(c,w,h)=>{c.fillStyle=tc("encre","#101218");c.fillRect(0,0,w,h);c.fillStyle=tc("clair","#7d889a");c.fillRect(w/2-111,120,222,240);
      dBruit(c,w,h,7000,[tcA("encre",0.08,"rgba(0,0,0,0.08)"),tcA("clair",0.04,"rgba(255,255,255,0.04)")]); c.globalAlpha=0.6;c.strokeStyle=ACC;c.lineWidth=14;c.beginPath();c.arc(w/2,240,62,0,7);c.stroke();c.globalAlpha=1;
      c.strokeStyle=tcA("encre",0.35,"rgba(0,0,0,0.35)");c.lineWidth=4;c.strokeRect(w/2-111,120,222,240);}),roughness:0.9};
  if(SP==="course") return {map:dTex(1024,768,(c,w,h)=>{c.fillStyle=tc("encre","#2b2d33");c.fillRect(0,0,w,h);dBruit(c,w,h,26000,[tcA("clair",0.07,"rgba(255,255,255,0.07)"),tcA("encre",0.18,"rgba(0,0,0,0.18)"),tcA("clair",0.06,"rgba(160,160,170,0.06)")]);
      for(let y=0;y<h;y+=48){c.fillStyle=(y/48)%2?tc("accent","#e23a3a"):tc("clair","#f2f2f2");c.fillRect(w/2-150,y,24,48);c.fillRect(w/2+126,y,24,48);}
      c.fillStyle=tcA("clair",0.85,"rgba(255,255,255,0.85)");for(let y=10;y<h;y+=90)c.fillRect(w/2-5,y,10,50);
      for(let i=0;i<9;i++)for(let j=0;j<2;j++){c.fillStyle=(i+j)%2?tc("encre","#111"):tc("clair","#f4f4f4");c.fillRect(w/2-126+i*28,250+j*28,28,28);}}),roughness:0.85};
  return {map:dTex(1024,768,(c,w,h)=>{const g=c.createLinearGradient(0,0,0,h);g.addColorStop(0,tc("encre","#0b0d13"));g.addColorStop(1,tc("encre","#171a22"));c.fillStyle=g;c.fillRect(0,0,w,h);
      dBruit(c,w,h,6000,[tcA("clair",0.03,"rgba(255,255,255,0.03)"),tcA("encre",0.12,"rgba(0,0,0,0.12)")]); c.strokeStyle=ACC;c.globalAlpha=0.85;c.lineWidth=8;c.beginPath();c.moveTo(0,36);c.lineTo(w,36);c.stroke();
      c.beginPath();c.arc(w/2,420,140,0,7);c.stroke();c.strokeRect(w/2-360,36,720,h+20);c.globalAlpha=1;}),roughness:0.32,metalness:0.15};
}
function balle(SP){   // → [objet, rayon au sol] ; boxe, course, arène : pas de balle
  if(SP==="foot") return [ballon(1.05),1.05];
  if(SP==="basket"){ const t=dTex(1024,512,(c,w,h)=>{c.fillStyle=tc("accent","#e2702b");c.fillRect(0,0,w,h);dBruit(c,w,h,12000,[tcA("encre",0.10,"rgba(0,0,0,0.10)"),tcA("clair",0.08,"rgba(255,200,150,0.08)")]);c.strokeStyle=tc("encre","#1a1210");c.lineWidth=10;
      c.beginPath();c.moveTo(0,h/2);c.lineTo(w,h/2);c.stroke();for(const x of [w/4,3*w/4]){c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke();}
      for(const x of [0,w/2,w]){c.beginPath();c.ellipse(x,h/2,w/9,h/2,0,0,7);c.stroke();}});
    return [new THREE.Mesh(new THREE.SphereGeometry(1,48,32),new THREE.MeshPhysicalMaterial({map:t,roughness:0.6,clearcoat:0.2})),1]; }
  if(SP==="tennis"){ const t=dTex(512,256,(c,w,h)=>{c.fillStyle=tc("bandeau","#d4ec3c");c.fillRect(0,0,w,h);dBruit(c,w,h,9000,[tcA("clair",0.18,"rgba(255,255,255,0.18)"),tcA("bandeau",0.12,"rgba(80,100,0,0.12)")]);c.strokeStyle=tc("clair","#f8f8f0");c.lineWidth=9;
      c.beginPath();for(let x=0;x<=w;x+=4){const y=h/2+Math.sin(x/w*Math.PI*4)*h*0.28; if(x)c.lineTo(x,y); else c.moveTo(x,y);}c.stroke();});
    return [new THREE.Mesh(new THREE.SphereGeometry(0.55,40,28),new THREE.MeshStandardMaterial({map:t,roughness:0.95})),0.55]; }
  if(SP==="ovale"){ const t=dTex(1024,512,(c,w,h)=>{c.fillStyle=tc("accent","#7b3f1e");c.fillRect(0,0,w,h);dBruit(c,w,h,12000,[tcA("encre",0.12,"rgba(0,0,0,0.12)"),tcA("clair",0.06,"rgba(255,220,180,0.06)")]);c.fillStyle=tc("clair","#f4efe6");
      c.fillRect(w*0.25-4,h*0.3,8,h*0.4);for(let k=0;k<8;k++)c.fillRect(w*0.25-22,h*0.32+k*h*0.05,44,7);});
    const m=new THREE.Mesh(new THREE.SphereGeometry(1,48,32),new THREE.MeshPhysicalMaterial({map:t,roughness:0.55,clearcoat:0.3})); m.scale.set(1.4,0.86,0.86); return [m,0.86]; }
  return [null,0];
}

const DECORS={
 // ── Sport : on est sur la pelouse, face au but, tribunes pleines et projecteurs dans la nuit ──
 async stade(){
  const SP=String(P.__sport||"neutre"), herbe=SP==="foot"||SP==="ovale";
  scene.fog=new THREE.Fog(new THREE.Color(herbe?tc("encre",0x06110b):tc("encre",0x07080d)),24,78);
  dSol(46,32,dMat(solSport(SP)),-6);
  const blanc=dMat({color:tc("clair",0xffffff),roughness:0.35,emissive:tc("clair",0xffffff),emissiveIntensity:0.25}), metal=dMat({color:tc("encre",0x1b1d24),metalness:0.6,roughness:0.4});
  if(SP==="foot"){
   for(const s of [-1,1]) dCyl(0.15,0.15,3.6,blanc,s*5,SOL+1.8,-20.6); const tr=dCyl(0.15,0.15,10.3,blanc,0,SOL+3.6,-20.6); tr.rotation.z=Math.PI/2;
   const filet=dTex(256,128,(c,w,h)=>{c.strokeStyle=tcA("clair",0.75,"rgba(255,255,255,0.75)");c.lineWidth=2;for(let i=0;i<=24;i++){c.beginPath();c.moveTo(i*w/24,0);c.lineTo(i*w/24,h);c.stroke();}for(let j=0;j<=10;j++){c.beginPath();c.moveTo(0,j*h/10);c.lineTo(w,j*h/10);c.stroke();}});
   const mf=new THREE.MeshBasicMaterial({map:filet,transparent:true,side:THREE.DoubleSide,depthWrite:false});
   dAdd(new THREE.Mesh(new THREE.PlaneGeometry(10,3.6),mf),0,SOL+1.8,-22.4); const toit=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(10,1.9),mf),0,SOL+3.55,-21.5); toit.rotation.x=-Math.PI/2+0.05;
  } else if(SP==="ovale"){
   for(const s of [-1,1]) dCyl(0.13,0.13,9.5,blanc,s*3.2,SOL+4.75,-20.6); const tb=dCyl(0.13,0.13,6.4,blanc,0,SOL+3,-20.6); tb.rotation.z=Math.PI/2;
  } else if(SP==="basket"){
   dCyl(0.2,0.2,3.0,metal,0,SOL+1.5,-22.6);
   dBoite(3.6,1.7,0.1,new THREE.MeshPhysicalMaterial({color:tc("clair",0xffffff),transparent:true,opacity:0.32,roughness:0.05}),0,SOL+3.4,-21.8);
   for(const [l,h,x,y] of [[1.3,0.06,0,3.75],[1.3,0.06,0,2.95],[0.06,0.8,-0.62,3.35],[0.06,0.8,0.62,3.35]]) dBoite(l,h,0.12,blanc,x,SOL+y,-21.7);
   const cer=dAdd(new THREE.Mesh(new THREE.TorusGeometry(0.55,0.06,12,40),dMat({color:tc("accent",0xff5a1f),metalness:0.5,roughness:0.35})),0,SOL+2.75,-21.1); cer.rotation.x=Math.PI/2;
   const filb=dTex(128,128,(c,w,h)=>{c.strokeStyle=tcA("clair",0.85,"rgba(255,255,255,0.85)");c.lineWidth=3;for(let i=-8;i<16;i++){c.beginPath();c.moveTo(i*16,0);c.lineTo(i*16+64,h);c.stroke();c.beginPath();c.moveTo(i*16+64,0);c.lineTo(i*16,h);c.stroke();}});
   dAdd(new THREE.Mesh(new THREE.CylinderGeometry(0.55,0.36,0.9,24,1,true),new THREE.MeshBasicMaterial({map:filb,transparent:true,side:THREE.DoubleSide,depthWrite:false})),0,SOL+2.3,-21.1);
  } else if(SP==="tennis"){
   const fil=dTex(512,64,(c,w,h)=>{c.strokeStyle=tcA("clair",0.7,"rgba(240,240,240,0.7)");c.lineWidth=1.5;for(let i=0;i<=128;i++){c.beginPath();c.moveTo(i*w/128,0);c.lineTo(i*w/128,h);c.stroke();}for(let j=0;j<=8;j++){c.beginPath();c.moveTo(0,j*h/8);c.lineTo(w,j*h/8);c.stroke();}});
   dAdd(new THREE.Mesh(new THREE.PlaneGeometry(16,1.05),new THREE.MeshBasicMaterial({map:fil,transparent:true,side:THREE.DoubleSide,depthWrite:false})),0,SOL+0.55,-13);
   dBoite(16,0.1,0.06,blanc,0,SOL+1.1,-13); for(const s of [-1,1]) dCyl(0.08,0.08,1.2,metal,s*8.1,SOL+0.6,-13);
  } else if(SP==="boxe"){
   const poteau=dMat({color:tc("clair",0xd9dde4),metalness:0.7,roughness:0.3}), coin=dMat({color:new THREE.Color(ACC),roughness:0.5});
   for(const [x,z] of [[-5,-17],[5,-17],[-5,-7],[5,-7]]){ dCyl(0.16,0.16,2.9,poteau,x,SOL+1.45,z); dBoite(0.42,0.5,0.42,coin,x,SOL+2.65,z); }
   [tc("accent","#d62839"),tc("clair","#f4f4f4"),tc("bandeau","#1d4ed8")].forEach((cl,k)=>{ const m=dMat({color:new THREE.Color(cl),roughness:0.45,emissive:new THREE.Color(cl),emissiveIntensity:0.25}), y=SOL+0.95+k*0.62;
     const fond=dCyl(0.06,0.06,10,m,0,y,-17); fond.rotation.z=Math.PI/2; for(const s of [-1,1]){ const cote=dCyl(0.06,0.06,10,m,s*5,y,-12); cote.rotation.x=Math.PI/2; } });
  } else if(SP==="course"){
   const dam=dTex(512,64,(c,w,h)=>{for(let i=0;i<32;i++)for(let j=0;j<4;j++){c.fillStyle=(i+j)%2?tc("encre","#111"):tc("clair","#f4f4f4");c.fillRect(i*w/32,j*h/4,w/32,h/4);}});
   for(const s of [-1,1]) dBoite(0.4,3.6,0.4,metal,s*6,SOL+1.8,-20.5);
   dAdd(new THREE.Mesh(new THREE.BoxGeometry(12.4,1.0,0.35),[metal,metal,metal,metal,new THREE.MeshStandardMaterial({map:dam,roughness:0.6}),metal]),0,SOL+3.3,-20.5);
  }
  // tribunes : des milliers de spectateurs, rangée par rangée, avec les flashs des téléphones
  const foule=dTex(1024,512,(c,w,h)=>{c.fillStyle=tc("encre","#0a0d16");c.fillRect(0,0,w,h);const cs=[tc("clair","#e9e9ee"),ACC,tc("bandeau","#c99a78"),tc("bandeau","#2f6fd6"),tc("bandeau","#f2d24a"),tc("bandeau","#8b5a3c"),tc("clair","#ffffff"),tc("accent","#b8232f")];
    for(let r=0;r<46;r++)for(let k=0;k<170;k++){const i=r*170+k;if((i*7919)%11<2)continue;c.fillStyle=cs[(i*31+r*7)%cs.length];c.globalAlpha=0.55+((i*13)%10)/25;c.fillRect(k*6+(r%2)*3,r*11+2,4,6);} c.globalAlpha=1;
    c.fillStyle=tcA("encre",0.5,"rgba(0,0,0,0.5)");for(let r=0;r<46;r+=6)c.fillRect(0,r*11,w,3);},[2,1]);
  const mt=new THREE.MeshBasicMaterial({map:foule,color:tc("clair",0xb8b8b8)});
  const t1=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(70,24),mt),0,SOL+13.5,-33); t1.rotation.x=-0.42;
  for(const s of [-1,1]){const t2=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(44,24),mt),s*27,SOL+13.5,-14); t2.rotation.set(-0.42,-s*1.1,0,"YXZ");}
  const pub=dTex(1024,32,(c,w,h)=>{for(let i=0;i<8;i++){c.fillStyle=i%2?ACC:tc("clair","#ffffff");c.fillRect(i*w/8,0,w/8,h);c.fillStyle=i%2?tc("clair","#ffffff"):tc("encre","#111");for(let k=0;k<5;k++)c.fillRect(i*w/8+14+k*22,10,12,12);}},[2,1]);
  const led=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(60,1.4),new THREE.MeshBasicMaterial({map:pub,fog:false,color:tc("clair",0xdddddd)})),0,SOL+0.75,-24.5);
  const flashs=new THREE.Points(new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute([...Array(90)].flatMap((_,i)=>[Math.sin(i*12.9)*30,SOL+5+((i*37)%17),-28-((i*13)%6)]),3)),new THREE.PointsMaterial({color:tc("clair",0xffffff),size:0.35,transparent:true,fog:false})); DEC.add(flashs);
  const proj=dTex(64,40,(c,w,h)=>{c.fillStyle=tc("encre","#222");c.fillRect(0,0,w,h);c.fillStyle=tc("clair","#fff");for(let i=0;i<6;i++)for(let j=0;j<4;j++){c.beginPath();c.arc(6+i*10.4,5+j*10,3.6,0,7);c.fill();}});
  for(const s of [-1,1]){ dCyl(0.25,0.35,24,dMat({color:tc("encre",0x14161c)}),s*9.5,SOL+12,-27); dAdd(new THREE.Mesh(new THREE.PlaneGeometry(4.4,2.7),new THREE.MeshBasicMaterial({map:proj,fog:false,color:new THREE.Color(3,3,3)})),s*9.5,SOL+24.5,-26.6);
    dLueur(tc("clair",0xffffff),17,s*9.5,SOL+24.5,-26.4,0.85); dFaisceau(tc("clair",0xdfeaff),34,10,s*9.5,SOL+24.5,-26.5,-0.5,s*-0.32,0.055); }
  const [b,rb]=balle(SP); if(b) dAdd(b,4.4,SOL+rb,-3.5);
  const tp=dAdd(trophee(),-7.6,SOL+0.5,-16); tp.scale.setScalar(1.9); dLueur(tc("bandeau",0xffd27a),8,-7.6,SOL+4,-16.4,0.35);   // sur les côtés : ne passent pas derrière le texte
  DEC.add(new THREE.HemisphereLight(tc("clair",0xdfe8ff),herbe?tc("bandeau",0x1c5a2a):(SP==="basket"?tc("encre",0x3a2a1c):tc("encre",0x22242c)),0.9));
  animeDecor=t=>{ if(b){ b.position.x=4.4-0.5*lisse(t/D); b.rotation.set(t*0.6,0.4,t*-0.9); } tp.rotation.y=t*0.5; led.material.map.offset.x=t*0.03; flashs.material.opacity=0.45+0.55*Math.abs(Math.sin(t*7)); flashs.rotation.y=Math.sin(t*23)*0.002; };
 },
 // ── Bouffe : un diner la nuit, carrelage brillant, néons, comptoir chromé, burger-frites en volume ──
 async cuisine(){
  scene.fog=new THREE.Fog(new THREE.Color(tc("encre",0x140904)),22,60);
  const dam=dTex(256,256,(c,w,h)=>{for(let i=0;i<4;i++)for(let j=0;j<4;j++){c.fillStyle=(i+j)%2?tc("clair","#f3e9da"):tc("encre","#2b1710");c.fillRect(i*64,j*64,64,64);}},[14,14]);
  dSol(50,50,new THREE.MeshPhysicalMaterial({map:dam,roughness:0.16,metalness:0.1,clearcoat:1,clearcoatRoughness:0.1}),-8);
  const mur=dTex(1024,768,(c,w,h)=>{const d=c.createLinearGradient(0,0,0,h);d.addColorStop(0,tc("encre","#1c0f0a"));d.addColorStop(0.6,tc("encre","#3a1c12"));c.fillStyle=d;c.fillRect(0,0,w,h);
    const y0=h*0.62;c.fillStyle=tc("clair","#efe6d6");c.fillRect(0,y0,w,h-y0);c.strokeStyle=tcA("encre",0.5,"rgba(60,40,30,0.5)");c.lineWidth=2;for(let j=0;j<10;j++){const y=y0+j*30;c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.stroke();for(let i=0;i<=18;i++){const x=i*60+(j%2)*30;c.beginPath();c.moveTo(x,y);c.lineTo(x,y+30);c.stroke();}}
    c.fillStyle=ACC;c.fillRect(0,y0-14,w,14);});
  dAdd(new THREE.Mesh(new THREE.PlaneGeometry(56,34),dMat({map:mur,roughness:0.6})),0,SOL+17,-19);
  // enseigne au néon : un burger dessiné en tubes de lumière
  const ens=new THREE.Group(); dAdd(ens,-5.2,SOL+13.2,-18.6); const tube=(geo,coul)=>{const m=new THREE.Mesh(geo,dNeon(coul,2.6));ens.add(m);return m;};
  tube(new THREE.TorusGeometry(1.7,0.1,12,48,Math.PI),tc("bandeau","#ffd166")).position.y=0.5; const barre=(y,coul,l=3.4)=>{const m=tube(new THREE.CapsuleGeometry(0.1,l,8,16),coul);m.rotation.z=Math.PI/2;m.position.y=y;};
  barre(0.25,tc("bandeau","#ffd166")); barre(-0.15,tc("bandeau","#7cff6b"),3.7); barre(-0.55,ACC); barre(-0.95,tc("bandeau","#ffd166")); tube(new THREE.TorusGeometry(1.7,0.1,12,48,Math.PI*0.5),tc("bandeau","#ffd166")).rotation.z=Math.PI*1.25; ens.children[5].position.y=0.35;
  dLueur(ACC,11,-5.2,SOL+13,-18.4,0.5); const fl=new THREE.Group(); dAdd(fl,5.4,SOL+13.4,-18.6);
  for(let i=0;i<3;i++){const m=new THREE.Mesh(new THREE.ConeGeometry(0.75,0.9,3),dNeon(i%2?tc("clair","#ffffff"):ACC,2.4));m.rotation.z=Math.PI;m.scale.z=0.15;m.position.y=-i*1.0;fl.add(m);} dLueur(ACC,8,5.4,SOL+12.4,-18.4,0.4);
  const lampes=[-4.6,0,4.6].map(x=>{const g2=new THREE.Group(); dAdd(g2,x,SOL+22,-9.5); dCyl(0.03,0.03,6,dMat({color:tc("encre",0x111111)}),0,-3,0,g2);
    const ab=dAdd(new THREE.Mesh(new THREE.ConeGeometry(1.0,0.9,32,1,true),dMat({color:tc("encre",0x2a2a2e),metalness:0.8,roughness:0.3,side:THREE.DoubleSide})),0,-6.2,0,g2);
    dAdd(new THREE.Mesh(new THREE.SphereGeometry(0.28,16,12),dNeon(tc("clair","#ffd9a0"),3)),0,-6.5,0,g2); dLueur(tc("accent",0xffc98a),5,0,-6.5,0.2,0.7,g2);
    const f=dFaisceau(tc("clair",0xffd29a),15,4.6,x,SOL+15.6,-9.5,0,0,0.05); return {g2,f}; });
  const bande=dTex(256,64,(c,w,h)=>{c.fillStyle=tc("clair","#f3e9da");c.fillRect(0,0,w,h);c.fillStyle=ACC;for(let i=0;i<8;i++)c.fillRect(i*32,0,16,h);},[6,1]);
  dBoite(34,3.0,2.6,dMat({map:bande,roughness:0.4}),0,SOL+1.5,-13.2); dBoite(34.4,0.22,3.0,new THREE.MeshPhysicalMaterial({color:tc("clair",0xffffff),metalness:1,roughness:0.12}),0,SOL+3.1,-13.2);
  for(const x of [-6.2,-2.1,2.1,6.2]){ dCyl(0.1,0.1,2.2,new THREE.MeshPhysicalMaterial({color:tc("clair",0xffffff),metalness:1,roughness:0.15}),x,SOL+1.1,-10.4); dCyl(0.75,0.75,0.3,dMat({color:tc("accent",0xc8282e),roughness:0.35}),x,SOL+2.3,-10.4); dCyl(0.55,0.6,0.08,dMat({color:tc("clair",0x999999),metalness:1,roughness:0.3}),x,SOL+0.04,-10.4); }
  const bg=dAdd(burger(),-3.9,SOL+3.25,-12.6); bg.scale.setScalar(1.45); const bg2=dAdd(burger(),4.2,SOL+3.25,-12.9); bg2.scale.setScalar(1.2);
  dAdd(frites(),-6.6,SOL+3.2,-12.9).scale.setScalar(1.25); dAdd(gobelet(),6.5,SOL+3.2,-12.8).scale.setScalar(1.3);
  DEC.add(new THREE.HemisphereLight(tc("clair",0xffe2c0),tc("encre",0x3a1c12),0.85));
  animeDecor=t=>{ bg.rotation.y=t*0.4; bg2.rotation.y=-t*0.3; lampes.forEach((l,i)=>{l.g2.rotation.z=Math.sin(t*0.9+i*1.3)*0.03;}); ens.children.forEach((m,i)=>{m.visible=!(i===2&&(t*10%17)<1);}); };
 },
 // ── Jeux et tech : salle d'arcade synthwave, sol quadrillé qui défile, arches de néon, bornes allumées ──
 async arcade(){
  scene.fog=new THREE.Fog(new THREE.Color(tc("encre",0x0a0420)),22,85);
  const C2=tc("bandeau","#2ee6ff"), grille=dTex(256,256,(c,w,h)=>{c.fillStyle=tc("encre","#07031a");c.fillRect(0,0,w,h);c.shadowColor=ACC;c.shadowBlur=10;c.strokeStyle=ACC;c.lineWidth=5;c.strokeRect(0,0,w,h);},[26,26]);
  const sol=dSol(90,90,new THREE.MeshBasicMaterial({map:grille}),-30);
  const soleil=dTex(512,512,(c,w,h)=>{const d=c.createLinearGradient(0,0,0,h);d.addColorStop(0,tc("bandeau","#ffe14a"));d.addColorStop(0.55,tc("accent","#ff5ea0"));d.addColorStop(1,tc("bandeau","#b72bff"));c.fillStyle=d;c.beginPath();c.arc(w/2,h/2,w/2-4,0,7);c.fill();
    c.globalCompositeOperation="destination-out";for(let i=0;i<7;i++)c.fillRect(0,h*0.52+i*36,w,8+i*3.2);});
  dAdd(new THREE.Mesh(new THREE.PlaneGeometry(26,26),new THREE.MeshBasicMaterial({map:soleil,transparent:true,fog:false})),0,SOL+11,-70); dLueur(tc("accent",0xff5ea0),60,0,SOL+11,-71,0.55);
  const arches=[-6,-13,-20,-28,-37].map((z,i)=>{const g2=new THREE.Group(); dAdd(g2,0,SOL,z); const m=dNeon(i%2?C2:ACC,2.2), L=10.6, Ht=19;
    for(const s of [-1,1]) dCyl(0.11,0.11,Ht,m,s*L/2,Ht/2,0,g2); const h=dCyl(0.11,0.11,L,m,0,Ht,0,g2);h.rotation.z=Math.PI/2; return g2;});
  const b1=dAdd(borne(),-3.5,SOL,-9.5); b1.rotation.y=0.45; b1.scale.setScalar(1.15); const b2=dAdd(borne(),3.6,SOL,-10.5); b2.rotation.y=-0.5; b2.scale.setScalar(1.15);
  dLueur(ACC,7,-3.3,SOL+4.2,-8.2,0.4); dLueur(tc("bandeau",0x2ee6ff),7,3.4,SOL+4.2,-9.2,0.4);
  const cubes=[...Array(16)].map((_,i)=>{const t=0.35+((i*37)%10)/14, m=dBoite(t,t,t,dMat({color:tc("encre",0x120a30),emissive:new THREE.Color(i%2?C2:ACC),emissiveIntensity:0.9,roughness:0.3}),Math.sin(i*12.9)*5.2,SOL+6+((i*53)%14),-7-((i*29)%18)); m.userData={y:m.position.y,i}; return m;});
  DEC.add(new THREE.HemisphereLight(tc("clair",0xb9a8ff),tc("encre",0x1a0840),0.8));
  animeDecor=t=>{ sol.material.map.offset.y=t*0.35; cubes.forEach(m=>{m.rotation.set(t*0.6+m.userData.i,t*0.4,0);m.position.y=m.userData.y+Math.sin(t*0.8+m.userData.i)*0.4;}); arches.forEach((a,i)=>{a.children.forEach(o=>{o.visible=!(((t*6+i*3)%19)<0.6);});}); };
 },
 // ── Insolite : le bureau de l'enquêteur, tableau de liège, photos reliées par un fil rouge, une seule lampe ──
 async enquete(){
  scene.fog=new THREE.Fog(new THREE.Color(tc("encre",0x05060a)),20,52);
  const beton=dTex(512,512,(c,w,h)=>{c.fillStyle=tc("encre","#1a1c22");c.fillRect(0,0,w,h);dBruit(c,w,h,9000,[tcA("clair",0.05,"rgba(255,255,255,0.05)"),tcA("encre",0.25,"rgba(0,0,0,0.25)")]);},[4,4]);
  dSol(50,40,dMat({map:beton,roughness:0.55,metalness:0.2}),-6);
  const tm=dTex(512,512,(c,w,h)=>{c.fillStyle=tc("encre","#1c2a2a");c.fillRect(0,0,w,h);dBruit(c,w,h,6000,[tcA("clair",0.03,"rgba(255,255,255,0.03)"),tcA("encre",0.2,"rgba(0,0,0,0.2)")]);c.fillStyle=tcA("encre",0.35,"rgba(0,0,0,0.35)");for(let i=0;i<8;i++)c.fillRect(i*64,0,2,h);},[3,2]);
  dAdd(new THREE.Mesh(new THREE.PlaneGeometry(50,34),dMat({map:tm,roughness:0.9})),0,SOL+17,-13.5);
  const tab=new THREE.Group(); dAdd(tab,0,SOL+10.6,-13.2);
  const liege=dTex(512,384,(c,w,h)=>{c.fillStyle=tc("accent","#b07a45");c.fillRect(0,0,w,h);dBruit(c,w,h,14000,[tc("bandeau","#8c5c30"),tc("accent","#c9935a"),tc("bandeau","#6f4420"),tc("bandeau","#d8a66d")]);});
  dBoite(15.4,10.4,0.3,dMat({color:tc("encre",0x3a2414),roughness:0.6}),0,0,-0.1,tab); dAdd(new THREE.Mesh(new THREE.PlaneGeometry(14.6,9.6),dMat({map:liege,roughness:0.95})),0,0,0.08,tab);
  const pos=[[-5.2,2.6],[-1.6,3.1],[2.2,2.4],[5.4,3.0],[-4.0,-1.6],[0.2,-0.9],[4.2,-1.9],[-1.9,-3.4],[2.3,-3.5]];
  pos.forEach((p,i)=>{ const t=dTex(256,300,(c,w,h)=>{c.fillStyle=tc("clair","#f6f1e6");c.fillRect(0,0,w,h);
      if(typeof imClip!=="undefined"&&imClip){const k=1.6+((i*37)%10)/8, sw=imClip.width/k, sh=sw*(210/228), sx=(imClip.width-sw)*(((i*53)%10)/10), sy=(imClip.height-sh)*(((i*29)%10)/10);c.filter="grayscale(0.7) contrast(1.15) sepia(0.25)";c.drawImage(imClip,sx,sy,sw,sh,14,14,228,210);c.filter="none";}
      else{const d=c.createLinearGradient(0,0,w,h);d.addColorStop(0,tc("encre","#3b4350"));d.addColorStop(1,tc("encre","#12151b"));c.fillStyle=d;c.fillRect(14,14,228,210);c.fillStyle=tcA("clair",0.22,"rgba(255,255,255,0.22)");c.beginPath();c.arc(128,96,38,0,7);c.fill();c.fillRect(70,140,116,84);}
      c.fillStyle=tc("encre","#333");for(let l=0;l<2;l++)c.fillRect(24,242+l*20,150-l*50,7);});
    const ph=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(2.3,2.7),new THREE.MeshBasicMaterial({map:t,color:tc("clair",0xcfcfcf)})),p[0],p[1],0.16+i*0.004,tab); ph.rotation.z=(((i*47)%9)-4)*0.035;
    dAdd(new THREE.Mesh(new THREE.SphereGeometry(0.13,12,10),dMat({color:tc("accent",0xe01f2d),roughness:0.3})),p[0],p[1]+1.15,0.3,tab); });
  [[0,1],[1,5],[5,2],[2,3],[4,5],[5,6],[5,7],[5,8],[0,4]].forEach(([a,b])=>{const A=new THREE.Vector3(pos[a][0],pos[a][1]+1.15,0.3), B=new THREE.Vector3(pos[b][0],pos[b][1]+1.15,0.3), L=A.distanceTo(B);
    const f=dAdd(new THREE.Mesh(new THREE.CylinderGeometry(0.035,0.035,L,6),new THREE.MeshBasicMaterial({color:tc("accent",0xe01f2d)})),(A.x+B.x)/2,(A.y+B.y)/2,0.3,tab); f.rotation.z=Math.atan2(B.y-A.y,B.x-A.x)-Math.PI/2;});
  for(const p of [[-6.4,0.4],[6.5,0.3],[0.3,3.9]]){const n=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(1.0,1.0),new THREE.MeshBasicMaterial({color:tc("bandeau",0xf2d24a)})),p[0],p[1],0.2,tab);n.rotation.z=p[0]*0.03;}
  const lampe=new THREE.Group(); dAdd(lampe,0,SOL+24,-9); dCyl(0.03,0.03,7,dMat({color:tc("encre",0x111111)}),0,-3.5,0,lampe);
  dAdd(new THREE.Mesh(new THREE.ConeGeometry(1.3,1.0,32,1,true),dMat({color:tc("encre",0x1f3a2c),metalness:0.6,roughness:0.35,side:THREE.DoubleSide})),0,-7.3,0,lampe);
  dAdd(new THREE.Mesh(new THREE.SphereGeometry(0.3,16,12),dNeon(tc("clair","#ffe2b0"),3)),0,-7.6,0,lampe); dLueur(tc("clair",0xffd9a0),6,0,-7.6,0.3,0.7,lampe);
  const f=dFaisceau(tc("clair",0xffe2b0),17,7.5,0,SOL+16.6,-9,0,0,0.06);
  const flaque=dAdd(new THREE.Mesh(new THREE.PlaneGeometry(22,22),new THREE.MeshBasicMaterial({map:texLueur,color:tc("clair",0xffd9a0),transparent:true,opacity:0.28,blending:THREE.AdditiveBlending,depthWrite:false})),0,SOL+0.03,-9); flaque.rotation.x=-Math.PI/2;
  const q=[]; try{ for(const [x,y,z,s,ry] of [[-3.9,SOL+2.3,-6.5,3.4,0.5],[4.1,SOL+1.8,-8,2.6,-0.6]]){const m=dAdd(new THREE.Mesh(await texte3d("?",{size:s,depth:s*0.3}),laque(new THREE.Color(ACC),{emissive:new THREE.Color(ACC),emissiveIntensity:0.35})),x,y,z);m.rotation.y=ry;m.userData={y,ry};q.push(m);} }catch(e){}
  const pous=new THREE.Points(new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute([...Array(260)].flatMap((_,i)=>[Math.sin(i*12.9)*7,SOL+((i*37)%170)/10,-4-((i*13)%10)]),3)),new THREE.PointsMaterial({color:tc("clair",0xffe9c8),size:0.06,transparent:true,opacity:0.55})); DEC.add(pous);
  DEC.add(new THREE.HemisphereLight(tc("clair",0xfff0d8),tc("encre",0x10141a),0.75));
  animeDecor=t=>{ lampe.rotation.z=Math.sin(t*0.8)*0.045; f.rotation.z=Math.sin(t*0.8)*0.045; pous.position.y=Math.sin(t*0.2)*0.4; pous.rotation.y=t*0.02; q.forEach((m,i)=>{m.position.y=m.userData.y+Math.sin(t*0.9+i*2)*0.25;m.rotation.y=m.userData.ry+Math.sin(t*0.5+i)*0.3;}); };
 },
 // ── Autres thèmes : plateau de tournage, sol laqué, barres de lumière, cercles au sol ──
 async studio(){
  scene.fog=new THREE.Fog(new THREE.Color(FOND),22,60);
  dSol(60,60,new THREE.MeshPhysicalMaterial({color:new THREE.Color(FOND).lerp(new THREE.Color(tc("encre",0x2a2a33)),0.6),roughness:0.2,metalness:0.5,clearcoat:1}),-10);
  const grad=dTex(64,512,(c,w,h)=>{const d=c.createLinearGradient(0,0,0,h);d.addColorStop(0,FOND);d.addColorStop(0.72,rgba(ACC,0.55));d.addColorStop(1,rgba(ACC,1));c.fillStyle=FOND;c.fillRect(0,0,w,h);c.fillStyle=d;c.fillRect(0,0,w,h);});
  dAdd(new THREE.Mesh(new THREE.CylinderGeometry(30,30,34,64,1,true,Math.PI*0.5,Math.PI),new THREE.MeshBasicMaterial({map:grad,side:THREE.BackSide})),0,SOL+17,2);
  const barres=[[-4.1,-9,9],[4.1,-9,9],[-6.6,-17,13],[6.6,-17,13],[0,-24,16]].map(([x,z,h],i)=>{const m=dAdd(new THREE.Mesh(new THREE.CapsuleGeometry(0.13,h,8,16),dNeon(i%2?tc("clair","#ffffff"):ACC,2.4)),x,SOL+h/2+0.4,z); dLueur(i%2?tc("clair",0xffffff):ACC,h*0.9,x,SOL+h/2,z-0.3,0.3); return m;});
  const cercles=[3.5,6,9].map((r,i)=>{const m=dAdd(new THREE.Mesh(new THREE.TorusGeometry(r,0.05,8,96),dNeon(ACC,1.6)),0,SOL+0.05,-6);m.rotation.x=Math.PI/2;return m;});
  DEC.add(new THREE.HemisphereLight(tc("clair",0xffffff),tc("encre",0x202028),0.7));
  animeDecor=t=>{ cercles.forEach((m,i)=>{m.scale.setScalar(1+0.06*Math.sin(t*1.2-i*0.9));}); barres.forEach((m,i)=>{m.visible=!(((t*5+i*4)%23)<0.5);}); };
 },
};
if(DECOR&&DECORS[DECOR]){ try{ await DECORS[DECOR](); }catch(e){ console.error("décor",e); }
  // voile de profondeur : le décor reste un lieu, mais sombre et calme derrière le sujet (un seul point d'attention par image, comme les références)
  const tv=dTex(256,512,(c,w,h)=>{const d=c.createRadialGradient(w/2,h*0.42,10,w/2,h*0.45,h*0.6);d.addColorStop(0,tcA("encre",0.62,"rgba(0,0,0,0.62)"));d.addColorStop(0.55,tcA("encre",0.5,"rgba(0,0,0,0.5)"));d.addColorStop(1,tcA("encre",0.32,"rgba(0,0,0,0.32)"));c.fillStyle=d;c.fillRect(0,0,w,h);
    c.globalCompositeOperation="destination-out";const f=c.createLinearGradient(0,h*0.765,0,h*0.845);f.addColorStop(0,tcA("encre",0,"rgba(0,0,0,0)"));f.addColorStop(1,tcA("encre",1,"rgba(0,0,0,1)"));c.fillStyle=f;c.fillRect(0,h*0.765,w,h);});   // s'efface avant de toucher le sol : pas de ligne de coupe
  const voile=new THREE.Mesh(new THREE.PlaneGeometry(1,1),new THREE.MeshBasicMaterial({map:tv,transparent:true,depthWrite:false,fog:false,toneMapped:false})); DEC.add(voile);
  const suite=animeDecor, dv=new THREE.Vector3();
  animeDecor=t=>{ if(suite) suite(t); cam.getWorldDirection(dv); voile.position.copy(cam.position).addScaledVector(dv,20.4); voile.quaternion.copy(cam.quaternion); const hv=2*Math.tan(THREE.MathUtils.degToRad(cam.fov/2))*20.4*1.03; voile.scale.set(hv*W/H*1.2,hv,1); };
  DEC.traverse(o=>o.layers.set(2)); fond.layers.set(2); cam.layers.enable(2); }
