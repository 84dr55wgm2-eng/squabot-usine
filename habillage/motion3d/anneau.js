
// anneau de progression en verre qui se remplit de lumière, grand chiffre au centre (pourcentage, note, minute de jeu)
const maxi=Number(P.max)||100, cible=cl((Number(P.valeur)||0)/maxi);
const grp=new THREE.Group(); scene.add(grp);
const piste=new THREE.Mesh(new THREE.TorusGeometry(3.1,0.42,48,160),verre({roughness:0.12,thickness:0.9,dispersion:0.5})); grp.add(piste);
let arc=null; const matArc=new THREE.MeshStandardMaterial({color:ACC,emissive:new THREE.Color(ACC),emissiveIntensity:1.25,roughness:0.3});
const bille=new THREE.Mesh(new THREE.SphereGeometry(0.3,32,24),new THREE.MeshStandardMaterial({color:tc("clair",0xffffff),emissive:tc("clair",0xffffff),emissiveIntensity:1.4})); grp.add(bille);
const centre=panneau(4.6,3.2); centre.position.z=0.4; grp.add(centre);
const titre=panneau(7.4,1.1); titre.position.set(0,-4.6,0.4); scene.add(titre);
{ const {c,g,t}=titre.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.6,"rgba(0,0,0,0.6)"); g.shadowBlur=16;
  const tx=String(P.texte||"").toUpperCase(); if(tx){ajuste(g,tx,800,150,c.width*0.94); g.fillText(tx,c.width/2,c.height/2);} t.needsUpdate=true; }
const eclats=[...Array(26)].map((_,i)=>{const m=new THREE.Mesh(new THREE.IcosahedronGeometry(0.07+0.06*((i*37)%5)/5,0),laque(i%3?tc("clair",0xffffff):ACC)); m.userData={a:i*2.4,r:4.2+((i*53)%10)/10*2.2,v:0.2+((i*17)%7)/20,z:-1.5+((i*29)%10)/4}; scene.add(m); return m;});
S.rendre=t=>{
  peindreFond(t);
  const e=ressort(t/0.8), k=sortie((t-0.35)/(D*0.55)), f=cible*k, ang=Math.max(0.001,f*Math.PI*2);
  if(arc){grp.remove(arc);arc.geometry.dispose();}
  arc=new THREE.Mesh(new THREE.TorusGeometry(3.1,0.2,24,Math.max(8,Math.round(160*f)),ang),matArc); arc.rotation.z=Math.PI/2-ang; grp.add(arc);          // part de midi, tourne dans le sens des aiguilles
  const a=Math.PI/2-ang; bille.position.set(3.1*Math.cos(a),3.1*Math.sin(a),0);
  const {c,g,t:tx}=centre.userData; g.clearRect(0,0,c.width,c.height); g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=rgba(ACC,0.8); g.shadowBlur=40;
  const dec=Number(P.decimales)||0, val=(cible*maxi*k).toFixed(dec).replace(".",","), uni=String(P.unite||"");
  const pop=1+0.2*Math.exp(-7*Math.max(0,t-0.35-D*0.55))*(t>0.35+D*0.55?1:0);
  g.save(); g.translate(c.width/2,c.height*0.46); g.scale(pop,pop); police(g,900,520); const w=g.measureText(val).width; g.fillText(val,uni&&uni.length<=2?-70:0,0);
  if(uni&&uni.length<=2){police(g,900,200,"texte"); g.fillStyle=ACC; g.textAlign="left"; g.fillText(uni,w/2-50,60);}
  else if(uni){g.fillStyle=ACC; ajuste(g,uni.toUpperCase(),900,170,c.width*0.7); g.textAlign="center"; g.fillText(uni.toUpperCase(),0,330);} g.restore(); tx.needsUpdate=true;
  grp.scale.setScalar(Math.max(0.001,e)); grp.position.y=0.5; grp.rotation.set(-0.12+Math.sin(t*0.6)*0.05,Math.sin(t*0.5)*0.22,0);
  titre.material.opacity=sortie((t-0.5)/0.5);
  eclats.forEach(m=>{const u=m.userData; m.position.set(u.r*Math.cos(u.a+t*u.v),0.8+u.r*Math.sin(u.a+t*u.v),u.z); m.rotation.set(t*u.v*3,t*u.v*2,0); m.scale.setScalar(e);});
  contre.position.set(5*Math.cos(t),4*Math.sin(t),5);
  cam.position.set(Math.sin(t*0.4)*1.2,0.2,17-1.3*lisse(t/D)); cam.lookAt(0,0,0); R.render(scene,cam);
};
