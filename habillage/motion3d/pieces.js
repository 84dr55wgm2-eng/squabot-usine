
// une somme d'argent : des pièces d'or tombent et s'empilent, le montant grimpe (transfert, cagnotte, prix, salaire)
const N=Math.min(26,Math.max(8,Number(P.pieces)||18)), ep=0.36, ray=1.9;
const geoP=new THREE.CylinderGeometry(ray,ray,ep,64,1), geoT=new THREE.TorusGeometry(ray-0.12,0.07,12,64);
const pieces=[...Array(N)].map((_,i)=>{ const grp=new THREE.Group(), m=new THREE.Mesh(geoP,matiere("or")); grp.add(m);
  const r1=new THREE.Mesh(geoT,matiere("or")); r1.rotation.x=Math.PI/2; r1.position.y=ep/2; grp.add(r1);
  grp.userData={i,dx:Math.sin(i*2.1)*0.14,dz:Math.cos(i*1.7)*0.14,ry:i*0.9}; scene.add(grp); return grp; });
const pile=-6.2, somme=panneau(8.4,2.4); somme.position.set(0,5.0,2); somme.renderOrder=10; somme.material.depthTest=false; scene.add(somme);
const titre=panneau(7.6,0.9); titre.position.set(0,3.3,2); titre.renderOrder=10; titre.material.depthTest=false; scene.add(titre);
{ const {c,g,t}=titre.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.6,"rgba(0,0,0,0.6)"); g.shadowBlur=16;
  const tx=String(P.texte||"").toUpperCase(); if(tx){ajuste(g,tx,800,130,c.width*0.94); g.fillText(tx,c.width/2,c.height/2);} t.needsUpdate=true; }
const fmt=v=>{const d=Number(P.decimales)||0; return v.toFixed(d).replace(".",",").replace(/\B(?=(\d{3})+(?!\d))/g," ");};
S.rendre=t=>{
  peindreFond(t);
  const fin=D*0.62;
  pieces.forEach(p=>{ const u=p.userData, t0=0.15+u.i*(fin-0.6)/N, x=cl((t-t0)/0.5), chute=x*x, y=pile+u.i*(ep+0.02);
    const reb=x>=1?Math.exp(-9*(t-t0-0.5))*Math.abs(Math.sin((t-t0-0.5)*16))*0.3:0;
    const haut=Math.max(y+2,1.9); p.position.set(u.dx,y+(1-chute)*(haut-y)+reb,u.dz); p.rotation.set((1-x)*2.2,u.ry+(1-x)*3,(1-x)*1.1); p.visible=t>t0; p.scale.setScalar(Math.min(1,0.2+x*4)); });   // la pièce naît sous le montant, jamais devant
  const k=sortie((t-0.2)/fin), val=(Number(P.valeur)||0)*k, pop=1+0.22*Math.exp(-7*Math.max(0,t-0.2-fin))*(t>0.2+fin?1:0);
  const {c,g,t:tx}=somme.userData; g.clearRect(0,0,c.width,c.height); g.textAlign="center"; g.textBaseline="middle"; g.save(); g.translate(c.width/2,c.height/2); g.scale(pop,pop);
  const s=fmt(val)+(P.unite?" "+String(P.unite):""); ajuste(g,s,900,430,c.width*0.94); const d=g.createLinearGradient(0,-200,0,200); d.addColorStop(0,tc("clair","#fff3c4")); d.addColorStop(0.5,tc("accent","#ffc44d")); d.addColorStop(1,tc("accent","#c9831a"));
  g.fillStyle=d; g.shadowColor=tcA("accent",0.7,"rgba(255,190,60,0.7)"); g.shadowBlur=46; g.fillText(s,0,0); g.restore(); tx.needsUpdate=true;
  titre.material.opacity=sortie(t/0.5);
  contre.position.set(5*Math.cos(t*0.9),-2+2*Math.sin(t),6);
  cam.position.set(Math.sin(t*0.4)*2.0,1.6-0.8*lisse(t/D),17.5); cam.lookAt(0,-0.4,0); R.render(scene,cam);
};
