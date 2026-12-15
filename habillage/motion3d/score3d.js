const eq=[{n:String(P.gauche||""),s:Number(P.score_gauche)||0},{n:String(P.droite||""),s:Number(P.score_droite)||0}];
const gagne=eq[0].s===eq[1].s?-1:(eq[0].s>eq[1].s?0:1);
const cartes=eq.map((e,i)=>{ const grp=new THREE.Group();
  const corps=new THREE.Mesh(dalle(7.6,3.3,0.6,0.62),verre({roughness:0.2,thickness:1.1,dispersion:0.25,attenuationDistance:1.6})); grp.add(corps);
  const lis=new THREE.Mesh(dalle(0.2,2.5,0.66,0.1),new THREE.MeshStandardMaterial({color:ACC,emissive:new THREE.Color(ACC),emissiveIntensity:i===gagne?2.4:0.25,roughness:0.3}));
  lis.position.x=-3.45; grp.add(lis);
  const txt=panneau(7.0,2.9); txt.position.z=0.4; grp.add(txt); grp.userData={txt,e,i}; scene.add(grp); return grp; });
const puce=panneau(7.4,1.1); puce.position.set(0,5.4,0.6); scene.add(puce);
const contreVS=panneau(1.9,1.3); contreVS.position.set(0,0,1.5); scene.add(contreVS);
function ecrire(grp,val,pop){ const {c,g,t}=grp.userData.txt.userData, e=grp.userData.e; g.clearRect(0,0,c.width,c.height);
  g.textBaseline="middle"; g.textAlign="left"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.55,"rgba(0,0,0,0.55)"); g.shadowBlur=18;
  ajuste(g,e.n.toUpperCase(),900,210,c.width*0.56,"texte"); g.fillText(e.n.toUpperCase(),c.width*0.09,c.height*0.52);
  g.textAlign="center"; g.fillStyle=grp.userData.i===gagne?ACC:tc("clair","#ffffff"); if(grp.userData.i===gagne){g.shadowColor=rgba(ACC,0.9);g.shadowBlur=50;}
  g.save(); g.translate(c.width*0.83,c.height*0.52); g.scale(pop,pop); police(g,900,400); g.fillText(String(val),0,0); g.restore(); t.needsUpdate=true; }
{ const {c,g,t}=puce.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tcA("clair",0.10,"rgba(255,255,255,0.10)");
  g.beginPath(); g.roundRect(c.width*0.12,c.height*0.1,c.width*0.76,c.height*0.8,c.height*0.4); g.fill();
  g.fillStyle=tc("clair","#ffffff"); ajuste(g,String(P.titre||"SCORE").toUpperCase(),800,110,c.width*0.66); g.fillText(String(P.titre||"SCORE").toUpperCase(),c.width/2,c.height*0.54); t.needsUpdate=true; }
{ const {c,g,t}=contreVS.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=ACC; g.beginPath(); g.arc(c.width/2,c.height/2,c.height*0.44,0,7); g.fill();
  g.fillStyle=tc("encre","#0b0b10"); police(g,900,120); g.fillText(String(P.entre||"–"),c.width/2,c.height*0.5); t.needsUpdate=true; }
S.rendre=t=>{
  peindreFond(t);
  cartes.forEach((grp,i)=>{ const a=ressort((t-0.1-i*0.16)/0.9), cote=i?1:-1;
    grp.position.set(cote*9*(1-a), (i?-2.2:2.2)+Math.sin(t*1.1+i*2)*0.07, 0.8*(1-a));
    grp.rotation.set(Math.sin(t*0.7+i)*0.04, cote*(0.95*(1-a))+Math.sin(t*0.5+i*1.7)*0.10-0.06*cote, cote*0.03);
    const k=sortie((t-0.75-i*0.12)/0.9), val=Math.round(grp.userData.e.s*k), pop=1+0.28*Math.exp(-7*Math.max(0,t-1.65-i*0.12))*(t>1.65+i*0.12?1:0);
    ecrire(grp,val,pop); });
  const b=ressort((t-0.45)/0.7); contreVS.scale.setScalar(Math.max(0.001,b)); contreVS.rotation.z=(1-b)*1.2;
  puce.position.y=5.4+(1-sortie(t/0.6))*1.6; puce.material.opacity=sortie(t/0.6);
  contre.position.set(5*Math.cos(t*0.8),gagne===1?-2.5:2.5,5);
  cam.position.set(Math.sin(t*0.4)*1.1,0.3,17-1.2*lisse(t/D)); cam.lookAt(0,0,0);
  R.render(scene,cam);
};
