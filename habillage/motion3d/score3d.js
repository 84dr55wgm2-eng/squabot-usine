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
