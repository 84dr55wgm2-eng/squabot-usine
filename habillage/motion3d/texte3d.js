
// mots énormes en vrai volume : chaque lettre tombe, rebondit, la caméra tourne autour. matiere : chrome | or | gonfle | verre | irise | neon
const lignes=String(P.texte||"").toUpperCase().split("\n").slice(0,4), mat=String(P.matiere||"chrome");
const gonfle=mat==="gonfle";
const bloc=new THREE.Group(); scene.add(bloc); const lettres=[];
const larg=Math.max(...lignes.map(l=>l.length),1), taille=Math.min(2.9,8.4/(larg*0.8)), FORT=String(P.fort||"").toUpperCase();
const opt={size:taille,depth:taille*(gonfle?0.55:0.42),bevelThickness:taille*(gonfle?0.16:0.05),bevelSize:taille*(gonfle?0.085:0.03),bevelSegments:gonfle?10:5,curveSegments:gonfle?10:8};
const interl=taille*1.24, y0=(lignes.length-1)*interl/2; let lmax=0.1;
for(let li=0;li<lignes.length;li++){ const mots=lignes[li], fort=FORT&&mots.includes(FORT); let x=0; const rang=[];
  for(const ch of mots){ if(ch===" "){x+=taille*0.36;continue;}
    const geo=await texte3d(ch,opt);
    const m=new THREE.Mesh(geo,fort&&!gonfle?new THREE.MeshPhysicalMaterial({color:ACC,metalness:0.85,roughness:0.16,clearcoat:1,emissive:new THREE.Color(ACC),emissiveIntensity:0.3}):(fort?laque(new THREE.Color(ACC),{roughness:0.14,emissive:new THREE.Color(ACC),emissiveIntensity:0.25}):matiere(mat)));
    m.userData={x:x+geo.userData.l/2,y:y0-li*interl,n:lettres.length}; x+=geo.userData.l+taille*0.08; rang.push(m); bloc.add(m); lettres.push(m); }
  rang.forEach(m=>m.userData.x-=x/2); lmax=Math.max(lmax,x); }
bloc.scale.setScalar(Math.min(1,7.0/lmax));                           // jamais plus large que l'écran
const hb=lignes.length*interl*Math.min(1,7.0/lmax); const sous=panneau(7.2,0.9); sous.position.set(0,-hb/2-0.9,0.5); scene.add(sous);
{ const {c,g,t}=sous.userData; g.textAlign="center"; g.textBaseline="middle"; g.fillStyle=tc("clair","#ffffff"); g.shadowColor=tcA("encre",0.6,"rgba(0,0,0,0.6)"); g.shadowBlur=16;
  const tx=String(P.sous_texte||""); if(tx){ajuste(g,tx,700,120,c.width*0.94,"texte"); g.fillText(tx,c.width/2,c.height/2);} t.needsUpdate=true; }
// formes abstraites de la même matière qui flottent au-dessus et en dessous : le cadre vertical n'est jamais vide
const POS={x:[-2.9,2.7,0.4,-2.4,2.9,-0.3],y:[0.6,2.2,1.6,2.6,0.4,3.4],z:[-1,-2.5,0.5,-1.5,-0.5,-3]};
const SEUL=!DECOR;          // dans un décor, rien d'ajouté autour du texte : le lieu suffit, l'image reste lisible
const formes=(!SEUL?[]:OBJ.length?[0,1,2,3,4,5].map(i=>objet(i,[2.3,1.7,1.9,1.6,2.1,1.5][i]))
  :[new THREE.TorusGeometry(0.62,0.24,32,64),new THREE.SphereGeometry(0.6,48,32),new THREE.CapsuleGeometry(0.34,0.8,16,32),new THREE.TorusKnotGeometry(0.45,0.16,128,24),new THREE.IcosahedronGeometry(0.62,0),new THREE.ConeGeometry(0.55,1.0,48)]
    .map((g2,i)=>new THREE.Mesh(g2,i%3===1?laque(new THREE.Color(ACC),{emissive:new THREE.Color(ACC),emissiveIntensity:0.2}):matiere(mat))))
  .map((m,i)=>{const haut=i%2===0; m.userData={x:POS.x[i],y:(haut?1:-1)*(hb/2+2.0+POS.y[i]),z:POS.z[i],i,plat:OBJ.length>0}; scene.add(m); return m;});
const sol=new THREE.Mesh(new THREE.CircleGeometry(9,64),new THREE.MeshPhysicalMaterial({color:tc("encre",0x08080c),metalness:0.6,roughness:0.28,transparent:true,opacity:0.0}));
S.rendre=t=>{
  peindreFond(t);
  lettres.forEach(m=>{ const u=m.userData, a=ressort((t-0.08-u.n*0.055)/0.75), b=cl((t-0.08-u.n*0.055)/0.3);
    m.position.set(u.x, u.y+(1-a)*5.5, (1-a)*-2.5+Math.sin(t*1.3+u.n*0.7)*0.05);
    m.rotation.set((1-a)*-1.6, Math.sin(t*0.9+u.n*0.5)*0.07, (1-a)*0.5*(u.n%2?1:-1)); m.scale.setScalar(Math.max(0.001,b)); });
  formes.forEach(m=>{const u=m.userData, a=ressort((t-0.3-u.i*0.08)/0.9); m.position.set(u.x+Math.sin(t*0.6+u.i)*0.25,0.5+u.y+Math.cos(t*0.5+u.i*1.3)*0.3,u.z); if(u.plat){m.quaternion.copy(cam.quaternion); m.rotateZ(Math.sin(t*0.8+u.i*1.7)*0.22+(u.i%2?0.18:-0.18));} else m.rotation.set(t*0.5+u.i,t*0.37+u.i*2,0); m.scale.setScalar(Math.max(0.001,a));});
  bloc.rotation.y=Math.sin(t*0.55)*0.26; bloc.rotation.x=-0.06+Math.sin(t*0.4)*0.04; bloc.position.y=0.5;
  sous.material.opacity=sortie((t-0.9)/0.5); sous.position.y=0.5-hb/2-0.75+(1-sortie((t-0.9)/0.5))*-0.6;
  contre.position.set(6*Math.cos(t*0.9),3*Math.sin(t*0.7),6);
  cam.position.set(Math.sin(t*0.35)*1.6,0.4,17-1.5*lisse(t/D)); cam.lookAt(0,0.3,0); R.render(scene,cam);
};
