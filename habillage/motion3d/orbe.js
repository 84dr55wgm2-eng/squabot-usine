
// orbe de métal liquide irisé qui respire et se déforme, un mot fort devant. matiere : irise | chrome | or | verre
const geo=new THREE.IcosahedronGeometry(3.0,48), base=geo.attributes.position.array.slice(), pos=geo.attributes.position;
const orbe=new THREE.Mesh(geo,matiere(P.matiere||"irise")); scene.add(orbe);
const mot=panneau(8.2,3.0); mot.position.set(0,0,4.2); scene.add(mot);
const sous=panneau(7.4,1.0); sous.position.set(0,-5.2,1); scene.add(sous);
{ const {c,g,t}=sous.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.6,"rgba(0,0,0,0.6)"); g.shadowBlur=16;
  const tx=String(P.sous_texte||""); if(tx){ajuste(g,tx,700,130,c.width*0.94); g.fillText(tx,c.width/2,c.height/2);} t.needsUpdate=true; }
const gouttes=[...Array(9)].map((_,i)=>{const m=new THREE.Mesh(new THREE.SphereGeometry(0.16+((i*31)%7)/22,32,24),orbe.material); m.userData={a:i*0.7,r:3.9+((i*13)%6)/3,v:0.5+((i*7)%5)/8,i}; scene.add(m); return m;});
S.rendre=t=>{
  peindreFond(t);
  const e=ressort(t/0.9), amp=0.34+0.5*Math.exp(-3*t);
  for(let i=0;i<pos.count;i++){ const x=base[3*i],y=base[3*i+1],z=base[3*i+2], n=1+amp*0.42*bruit(x*0.55+t*0.9,y*0.55-t*0.7,z*0.55+t*0.5); pos.setXYZ(i,x*n,y*n,z*n); }
  pos.needsUpdate=true; geo.computeVertexNormals();
  orbe.scale.setScalar(Math.max(0.001,e)); orbe.rotation.set(t*0.2,t*0.33,0); orbe.position.y=0.6;
  gouttes.forEach(m=>{const u=m.userData, a=u.a+t*u.v; m.position.set(u.r*Math.cos(a),0.6+u.r*Math.sin(a)*0.8,Math.sin(a*1.3+u.i)*1.5); m.scale.setScalar(Math.max(0.001,e*(0.8+0.3*Math.sin(t*2+u.i))));});
  const {c,g,t:tx}=mot.userData; g.clearRect(0,0,c.width,c.height); g.textAlign="center"; g.textBaseline="middle";
  const txt=String(P.texte||"").toUpperCase(), a2=ressort((t-0.45)/0.7); g.save(); g.translate(c.width/2,c.height/2); g.scale(0.6+0.4*a2,0.6+0.4*a2); g.globalAlpha=cl((t-0.45)/0.25);
  ajuste(g,txt,900,560,c.width*0.94); g.lineWidth=26; g.strokeStyle=tcA("encre",0.55,"rgba(0,0,0,0.55)"); g.lineJoin="round"; g.strokeText(txt,0,10); g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.7,"rgba(0,0,0,0.7)"); g.shadowBlur=40; g.fillText(txt,0,10); g.restore(); tx.needsUpdate=true;
  mot.position.y=0.6; sous.material.opacity=sortie((t-0.9)/0.5);
  contre.position.set(6*Math.cos(t*1.1),4*Math.sin(t*0.8),6);
  cam.position.set(Math.sin(t*0.45)*1.4,0.3,17-1.4*lisse(t/D)); cam.lookAt(0,0.3,0); R.render(scene,cam);
};
