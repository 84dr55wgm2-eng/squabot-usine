
// Terre en volume : le pays s'allume, la planète tourne jusqu'à lui ; avec « puis », un arc lumineux file vers le second pays
const monde=topojson.feature(ATLAS,ATLAS.objects.countries).features, A=String(P.pays||"France"), B=String(P.puis||"");
const trouve=n=>monde.find(d=>d.properties.name===n), fa=trouve(A), fb=B?trouve(B):null;
const ca=fa?d3.geoCentroid(fa):[2,47], cb=fb?d3.geoCentroid(fb):null;
const TW=2048, TH=1024, proj=d3.geoEquirectangular().scale(TW/(2*Math.PI)).translate([TW/2,TH/2]);
function carte(lumiere){ const c=document.createElement("canvas"); c.width=TW; c.height=TH; const g2=c.getContext("2d"), chemin=d3.geoPath(proj,g2);
  g2.fillStyle=lumiere?"#000000":tc("encre","#10213d"); g2.fillRect(0,0,TW,TH);
  if(!lumiere){ g2.strokeStyle=tcA("clair",0.07,"rgba(255,255,255,0.07)"); g2.lineWidth=1; g2.beginPath(); chemin(d3.geoGraticule10()); g2.stroke(); }
  monde.forEach(d=>{ const vif=d===fa||d===fb; g2.beginPath(); chemin(d);
    g2.fillStyle=lumiere?(vif?"#ffffff":"#000000"):(vif?ACC:(PALETTE?new THREE.Color(FOND).lerp(new THREE.Color(PALETTE.clair),.16).getStyle():"#4a6190")); g2.fill();
    if(!lumiere){ g2.strokeStyle=tc("encre","#0a1322"); g2.lineWidth=1.2; g2.stroke(); } });
  const t=new THREE.CanvasTexture(c); t.colorSpace=THREE.SRGBColorSpace; t.anisotropy=8; return t; }
const RAY=3.9, incl=new THREE.Group(), terre=new THREE.Mesh(new THREE.SphereGeometry(RAY,128,96),
  new THREE.MeshPhysicalMaterial({map:carte(false),emissiveMap:carte(true),emissive:new THREE.Color(ACC),emissiveIntensity:1.5,roughness:0.85,metalness:0,envMapIntensity:0.25}));
incl.add(terre); scene.add(incl); incl.position.y=-0.9;
const halo=new THREE.Mesh(new THREE.SphereGeometry(RAY*1.09,64,48),new THREE.MeshBasicMaterial({color:ACC,transparent:true,opacity:0.13,side:THREE.BackSide})); incl.add(halo);
const dir=(lon,lat,r=1)=>{const ph=(lon+180)/180*Math.PI, la=lat/180*Math.PI; return new THREE.Vector3(-Math.cos(ph)*Math.cos(la)*r,Math.sin(la)*r,Math.sin(ph)*Math.cos(la)*r);};
const face=c=>{const v=dir(c[0],c[1]); return {ry:Math.atan2(-v.x,v.z),rx:c[1]/180*Math.PI};};
const va=face(ca), vb=cb?face(cb):va;
const epingle=c=>{ const grp=new THREE.Group(), p=dir(c[0],c[1],RAY*1.035); grp.position.copy(p); grp.lookAt(p.clone().multiplyScalar(2));
  const pt=new THREE.Mesh(new THREE.SphereGeometry(0.12,24,16),new THREE.MeshBasicMaterial({color:tc("clair",0xffffff)})); grp.add(pt);
  const onde=new THREE.Mesh(new THREE.RingGeometry(0.2,0.27,48),new THREE.MeshBasicMaterial({color:tc("clair",0xffffff),transparent:true,side:THREE.DoubleSide})); grp.add(onde); grp.userData={onde}; terre.add(grp); return grp; };
const ea=epingle(ca), eb=cb?epingle(cb):null;
let arc=null, tete=null, courbe=null;
if(cb){ const p0=dir(ca[0],ca[1]), p1=dir(cb[0],cb[1]), ang=p0.angleTo(p1), pts=[];
  for(let i=0;i<=64;i++){const k=i/64, v=p0.clone().multiplyScalar(Math.sin((1-k)*ang)).add(p1.clone().multiplyScalar(Math.sin(k*ang))).normalize(); pts.push(v.multiplyScalar(RAY*(1.04+0.13*Math.sin(Math.PI*k)*Math.min(1,ang))));}
  courbe=new THREE.CatmullRomCurve3(pts); tete=new THREE.Mesh(new THREE.SphereGeometry(0.24,24,16),new THREE.MeshBasicMaterial({color:tc("clair",0xffffff)})); terre.add(tete); }
const matArc=new THREE.MeshBasicMaterial({color:tc("clair",0xffffff)}), matLueur=new THREE.MeshBasicMaterial({color:ACC,transparent:true,opacity:0.38,blending:THREE.AdditiveBlending,depthWrite:false}); let lueur=null;
const titre=panneau(6.6,1.5); titre.position.set(0,5.3,1); scene.add(titre);
{ const {c,g,t}=titre.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.6,"rgba(0,0,0,0.6)"); g.shadowBlur=18;
  const tx=String(P.titre||"").toUpperCase(); if(tx){ajuste(g,tx,900,260,c.width*0.94); g.fillText(tx,c.width/2,c.height/2);} t.needsUpdate=true; }
const bas=panneau(6.4,0.9); bas.position.set(0,-6.3,1); scene.add(bas);
{ const {c,g,t}=bas.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=ACC; g.shadowColor=tcA("encre",0.6,"rgba(0,0,0,0.6)"); g.shadowBlur=16;
  const tx=String(P.sous_texte||"").toUpperCase(); if(tx){ajuste(g,tx,800,150,c.width*0.94); g.fillText(tx,c.width/2,c.height/2);} t.needsUpdate=true; }
const etoiles=new THREE.Points(new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute([...Array(600)].flatMap((_,i)=>[Math.sin(i*12.9)*14,Math.cos(i*78.2)*16,-3-((i*37)%10)/5]),3)),new THREE.PointsMaterial({color:tc("clair",0xffffff),size:0.05,transparent:true,opacity:0.7})); scene.add(etoiles);
S.rendre=t=>{
  peindreFond(t);
  const e=ressort(t/0.9), k1=lisse((t-0.1)/(D*(cb?0.38:0.6))), k2=cb?lisse((t-D*0.46)/(D*0.42)):0;
  terre.rotation.y=va.ry-2.6*(1-k1)+(vb.ry-va.ry)*k2; incl.rotation.x=(va.rx*k1+(vb.rx-va.rx)*k2)*0.9; incl.scale.setScalar(Math.max(0.001,e));
  const pouls=(t*0.9)%1; [ea,eb].forEach((p,i)=>{ if(!p) return; const vu=i?k2>0.9:k1>0.7; p.visible=vu; p.userData.onde.scale.setScalar(1+pouls*3.2); p.userData.onde.material.opacity=1-pouls; });
  if(courbe){ if(arc){terre.remove(arc);arc.geometry.dispose();arc=null; terre.remove(lueur);lueur.geometry.dispose();lueur=null;}
    if(k2>0.01){ const sous=new THREE.CatmullRomCurve3(courbe.getPoints(64).slice(0,Math.max(2,Math.round(64*k2)+1))); arc=new THREE.Mesh(new THREE.TubeGeometry(sous,64,0.085,12,false),matArc); terre.add(arc);
      lueur=new THREE.Mesh(new THREE.TubeGeometry(sous,64,0.26,12,false),matLueur); terre.add(lueur); }
    tete.visible=k2>0.01&&k2<0.999; tete.position.copy(courbe.getPoint(cl(k2))); }
  titre.material.opacity=sortie((t-0.3)/0.5); bas.material.opacity=sortie((t-0.8)/0.5); titre.position.y=5.3+(1-sortie((t-0.3)/0.5))*1.2;
  contre.position.set(6*Math.cos(t*0.5),2,6);
  cam.position.set(Math.sin(t*0.3)*0.8,0.3,17-1.2*lisse(t/D)); cam.lookAt(0,0,0); R.render(scene,cam);
};
