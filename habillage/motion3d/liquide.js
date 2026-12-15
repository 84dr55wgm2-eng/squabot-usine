R.localClippingEnabled=true;
const cible=cl((Number(P.valeur)||0)/(Number(P.maxi)||100)), bas=-2.9, haut=2.9, ray=1.35;
const plan=new THREE.Plane(new THREE.Vector3(0,-1,0),0);
const tube=new THREE.Mesh(new THREE.CapsuleGeometry(ray+0.16,haut-bas-2*ray,24,64),verre({roughness:0.02,thickness:0.35,dispersion:0.4,attenuationDistance:8})); scene.add(tube);
const liq=new THREE.Mesh(new THREE.CapsuleGeometry(ray,haut-bas-2*ray,24,64),new THREE.MeshPhysicalMaterial({color:new THREE.Color(ACC),emissive:new THREE.Color(ACC),emissiveIntensity:0.55,roughness:0.15,clearcoat:1,clippingPlanes:[plan],side:THREE.DoubleSide})); scene.add(liq);
const surface=new THREE.Mesh(new THREE.CircleGeometry(ray,64),new THREE.MeshPhysicalMaterial({color:new THREE.Color(ACC).lerp(new THREE.Color(tc("clair",0xffffff)),0.35),emissive:new THREE.Color(ACC),emissiveIntensity:0.9,roughness:0.1,side:THREE.DoubleSide})); scene.add(surface);
const bulles=[...Array(14)].map((_,i)=>{const m=new THREE.Mesh(new THREE.SphereGeometry(0.05+0.06*((i*37)%7)/7,16,16),new THREE.MeshBasicMaterial({color:tc("clair",0xffffff),transparent:true,opacity:0.55,clippingPlanes:[plan]}));scene.add(m);return m;});
const groupe=new THREE.Group(); [tube,liq,surface,...bulles].forEach(m=>groupe.add(m)); scene.add(groupe); groupe.position.set(0,1.3,0);
const chiffre=panneau(7.0,2.4); chiffre.position.set(0,-3.5,1); scene.add(chiffre);
const legende=panneau(7.0,0.9); legende.position.set(0,-5.0,1); scene.add(legende);
{ const {c,g,t}=legende.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); ajuste(g,String(P.texte||"").toUpperCase(),800,130,c.width*0.94);
  g.fillText(String(P.texte||"").toUpperCase(),c.width/2,c.height/2); t.needsUpdate=true; }
S.rendre=t=>{
  peindreFond(t);
  const k=sortie((t-0.3)/(Math.min(2.2,D*0.6))), niv=bas+(haut-bas)*cible*k, vague=Math.exp(-1.2*Math.max(0,t-0.3))*0.22;
  const incl=Math.sin(t*5.2)*vague;                                   // le liquide ballotte puis se calme
  const nrm=new THREE.Vector3(Math.sin(incl),-Math.cos(incl),0); plan.setFromNormalAndCoplanarPoint(nrm,new THREE.Vector3(0,niv+groupe.position.y,0));
  surface.position.set(0,niv,0); surface.rotation.set(-Math.PI/2,0,0); surface.rotateOnWorldAxis(new THREE.Vector3(0,0,1),incl);
  bulles.forEach((b,i)=>{const u=((t*0.5+i*0.173)%1); b.position.set(Math.sin(i*2.4+t)*ray*0.6,bas+0.2+u*(niv-bas),Math.cos(i*1.7)*ray*0.5);});
  groupe.rotation.set(0.05,Math.sin(t*0.6)*0.22,Math.sin(t*0.9)*0.03); groupe.position.y=1.3+(1-ressort(t/0.9))*-7;
  const {c,g,t:tx}=chiffre.userData; g.clearRect(0,0,c.width,c.height); g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff");
  g.shadowColor=rgba(ACC,0.9); g.shadowBlur=60; police(g,900,520);
  g.fillText(String(Math.round((Number(P.valeur)||0)*k))+String(P.unite??"%"),c.width/2,c.height*0.52); tx.needsUpdate=true;
  legende.material.opacity=sortie((t-0.6)/0.5);
  cam.position.set(Math.sin(t*0.4)*0.9,0.2,17-1.0*lisse(t/D)); cam.lookAt(0,0,0);
  R.render(scene,cam);
};
