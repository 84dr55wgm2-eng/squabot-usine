const lignes=String(P.texte||"").toUpperCase().split("\n").slice(0,4), fort=String(P.fort||"").toUpperCase();
function dessus(g,t){
  const n=lignes.length, haut=Math.min(300,1100/n); let y0=H*0.44-(n-1)*haut*0.5;
  lignes.forEach((l,i)=>{ const a=sortie((t-0.12-i*0.13)/0.45), taille=ajuste(g,l,900,haut*0.98,W*0.76);
    g.save(); g.globalAlpha=a; g.textAlign="center"; g.textBaseline="middle";
    const y=y0+i*haut+(1-a)*90;
    if(fort&&l.includes(fort)){ g.shadowColor=rgba(ACC,0.9); g.shadowBlur=60; g.fillStyle=ACC; } else g.fillStyle=tc("clair","#f6f3ec");
    g.fillText(l,W/2,y); g.restore(); });
  if(P.sous_texte){ const a=sortie((t-0.75)/0.5); g.save(); g.globalAlpha=a*0.86; g.textAlign="center"; g.fillStyle=tc("clair","#ffffff");
    ajuste(g,String(P.sous_texte),700,64,W*0.74,"texte"); g.fillText(String(P.sous_texte),W/2,y0+n*haut+40+(1-a)*30); g.restore(); }
}
cam.fov=30; caleFond(20);                                  // longue focale : le verre déforme le texte sans l'écraser
const anneau=P.forme==="anneau";
const geo=anneau?new THREE.TorusGeometry(1.5,0.52,96,220):(()=>{const s=new THREE.SphereGeometry(1.9,128,64);s.scale(1,1,0.42);return s;})();
const lentille=new THREE.Mesh(geo,verre()); scene.add(lentille);
S.rendre=t=>{
  peindreFond(t,dessus);
  const m=sortie(t/1.5), p=lisse(t/D);
  lentille.position.set(Math.sin(t*0.9+0.4)*1.25, -6.2*(1-m)+1.9-3.2*p+Math.sin(t*1.3)*0.08, 2.2);   // monte, puis balaie les lignes de haut en bas
  lentille.scale.setScalar(0.72+0.2*m);
  lentille.rotation.set(anneau?0.5+t*0.32:Math.sin(t*0.8)*0.4, anneau?t*0.5:Math.sin(t*0.6)*0.55+0.2, anneau?0.2+t*0.1:0);
  cam.position.set(Math.sin(t*0.35)*0.5,0,16-0.9*p); cam.lookAt(0,0,0);
  R.render(scene,cam);
};
