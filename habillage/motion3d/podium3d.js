const V=(P.valeurs||[]).slice(0,5).map(x=>({n:String(x[0]),v:Number(x[1])||0})), maxi=Math.max(1,...V.map(x=>x.v)), n=V.length;
const l=Math.min(2.0,7.2/n-0.36), pas=l+0.36, x0=-(n-1)*pas/2, sol=-5.0, hMax=8.2;
const plancher=new THREE.Mesh(new THREE.PlaneGeometry(40,40),new THREE.MeshStandardMaterial({color:new THREE.Color(FOND).multiplyScalar(1.6),roughness:0.28,metalness:0.75}));
plancher.rotation.x=-Math.PI/2; plancher.position.y=sol; scene.add(plancher);
const cols=V.map((e,i)=>{ const premier=e.v===maxi, grp=new THREE.Group();
  const corps=new THREE.Mesh(dalle(l,1,l*0.8,0.16),premier?laque(new THREE.Color(ACC),{emissive:new THREE.Color(ACC),emissiveIntensity:0.35}):verre({roughness:0.12,thickness:1.4,dispersion:0.3}));
  grp.add(corps); const val=panneau(2.4,1.0); grp.add(val); const nom=panneau(2.4,0.62); grp.add(nom);
  grp.position.x=x0+i*pas; grp.userData={corps,val,nom,e,premier}; scene.add(grp);
  { const {c,g,t}=nom.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.7,"rgba(0,0,0,0.7)"); g.shadowBlur=14;
    ajuste(g,e.n.toUpperCase(),800,96,c.width*0.94,"texte"); g.fillText(e.n.toUpperCase(),c.width/2,c.height/2); t.needsUpdate=true; }
  return grp; });
const tete=panneau(7.6,1.2); tete.position.set(0,6.2,0); scene.add(tete);
{ const {c,g,t}=tete.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); ajuste(g,String(P.titre||"").toUpperCase(),900,150,c.width*0.94);
  g.fillText(String(P.titre||"").toUpperCase(),c.width/2,c.height/2); t.needsUpdate=true; }
S.rendre=t=>{
  peindreFond(t);
  cols.forEach((grp,i)=>{ const {corps,val,nom,e,premier}=grp.userData, a=ressort((t-0.25-i*0.14)/1.0), h=Math.max(0.05,hMax*e.v/maxi*a);
    corps.scale.set(1,h,1); corps.position.y=sol+h/2; nom.position.set(0,sol+0.42,l*0.4+0.75); nom.scale.x=Math.min(1,pas/2.4*0.97); nom.rotation.x=-0.5; val.position.set(0,sol+h+0.8,0.3);
    const k=sortie((t-0.25-i*0.14)/1.1), {c,g,t:tx}=val.userData; g.clearRect(0,0,c.width,c.height); g.textAlign="center"; g.textBaseline="middle";
    g.fillStyle=premier?ACC:tc("clair","#ffffff"); g.shadowColor=premier?rgba(ACC,0.9):tcA("encre",0.6,"rgba(0,0,0,0.6)"); g.shadowBlur=premier?40:14;
    police(g,900,190); g.fillText(String(Math.round(e.v*k))+(P.unite||""),c.width/2,c.height/2); tx.needsUpdate=true; });
  tete.material.opacity=sortie(t/0.6); tete.position.y=6.2+(1-sortie(t/0.6))*1.2;
  const p=lisse(t/D); cam.position.set(-2.2+4.4*p,1.4,17.5-1.2*p); cam.lookAt(0,0.2,0);
  R.render(scene,cam);
};
