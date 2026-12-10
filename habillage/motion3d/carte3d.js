
// carte en verre dépoli flottante : une citation, une déclaration, un message. Elle arrive en pivotant, penche avec la caméra.
const grp=new THREE.Group(); scene.add(grp);
const L=7.5, Hc=Math.min(11,5.4+String(P.texte||"").length/20);
const corps=new THREE.Mesh(dalle(L,Hc,0.34,0.6),new THREE.MeshPhysicalMaterial({color:new THREE.Color(FOND).lerp(new THREE.Color(ACC),0.16),transmission:0.55,thickness:1.2,ior:1.3,roughness:0.4,metalness:0.1,clearcoat:1,clearcoatRoughness:0.12})); grp.add(corps);
const bord=new THREE.Mesh(dalle(L+0.14,Hc+0.14,0.06,0.66),new THREE.MeshStandardMaterial({color:ACC,emissive:new THREE.Color(ACC),emissiveIntensity:1.6,roughness:0.4})); bord.position.z=-0.2; grp.add(bord);
const txt=panneau(L-0.5,Hc-0.5,200); txt.position.z=0.26; grp.add(txt);
function couper(g2,s,larg){const mots=s.split(/\s+/),out=[];let cur="";for(const m of mots){const e=cur?cur+" "+m:m;if(g2.measureText(e).width>larg&&cur){out.push(cur);cur=m;}else cur=e;} if(cur)out.push(cur);return out;}
const pastille=new THREE.Mesh(new THREE.SphereGeometry(0.5,48,32),matiere("irise")); pastille.position.set(-L/2+0.2,Hc/2-0.1,0.5); grp.add(pastille);
S.rendre=t=>{
  peindreFond(t);
  const {c,g,t:tx}=txt.userData; g.clearRect(0,0,c.width,c.height); g.textBaseline="top"; g.textAlign="left";
  g.fillStyle=ACC; g.font="900 300px T, system-ui, sans-serif"; g.fillText("“",c.width*0.05,-10);
  let taille=150; g.font=`800 ${taille}px T, system-ui, sans-serif`; let li=couper(g,String(P.texte||""),c.width*0.88);
  const dispo=c.height*0.66; while(li.length*taille*1.18>dispo&&taille>44){taille-=6; g.font=`800 ${taille}px T, system-ui, sans-serif`; li=couper(g,String(P.texte||""),c.width*0.88);}
  const total=li.join(" ").length, vus=Math.round(total*cl((t-0.5)/(D*0.45))); let n=0; g.fillStyle="#ffffff"; g.shadowColor="rgba(0,0,0,0.5)"; g.shadowBlur=14;
  li.forEach((l,i)=>{const part=l.slice(0,Math.max(0,vus-n)); n+=l.length+1; g.fillText(part,c.width*0.06,c.height*0.2+i*taille*1.18);});
  if(P.auteur){g.font="700 76px T, system-ui, sans-serif"; g.fillStyle="rgba(255,255,255,0.82)"; g.shadowBlur=8; g.globalAlpha=cl((t-0.5-D*0.45)/0.3); g.fillText("— "+String(P.auteur),c.width*0.06,c.height*0.89); g.globalAlpha=1;}
  tx.needsUpdate=true;
  const a=ressort(t/0.9); grp.position.set(0,0.3+(1-a)*-9+Math.sin(t*0.9)*0.1,0); grp.rotation.set(-0.1+(1-a)*0.9+Math.sin(t*0.6)*0.03,(1-a)*-1.1+Math.sin(t*0.5)*0.16,(1-a)*0.3+0.02);
  pastille.rotation.y=t;
  contre.position.set(5*Math.cos(t*0.8),3,5);
  cam.position.set(Math.sin(t*0.4)*1.0,0.2,17-1.0*lisse(t/D)); cam.lookAt(0,0.2,0); R.render(scene,cam);
};
