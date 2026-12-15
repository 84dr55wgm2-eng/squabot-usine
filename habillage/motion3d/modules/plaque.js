import * as THREE from "three";
import {RoundedBoxGeometry} from "./jsm/geometries/RoundedBoxGeometry.js";

// La vidéo est ajoutée après WebGL. On conserve l'alpha pour cette incrustation.
// Les reflets se limitent au biseau et à une bande mobile, sans éclairer toute la face.
export function vitrine(bloc, style, options, premium, accent){
  const box=new THREE.Box3().setFromObject(bloc);
  const taille=box.getSize(new THREE.Vector3());
  const w=taille.x*(options.marge_x||(premium?1.085:1.1)), h=taille.y*(options.marge_y||(premium?1.37:1.32));
  const plaque=new THREE.Group();
  box.getCenter(plaque.position);
  plaque.position.z=premium?-.48:-.9;
  const uniforme={
    temps:{value:0}, taille:{value:new THREE.Vector2(w,h)},
    teinte:{value:new THREE.Color(options.teinte??"#08102a")},
    led:{value:new THREE.Color(options.led??accent)},
    intensite:{value:options.intensite??1}, refletForce:{value:options.reflet??1},
    opacite:{value:options.opacite??.9}
  };
  const verre=new THREE.ShaderMaterial({
    transparent:true, depthWrite:false, toneMapped:false,
    uniforms:uniforme, defines:{[premium?style.toUpperCase():"SIMPLE"]:1},
    vertexShader:`
      varying vec2 p;
      varying vec3 n;
      void main(){
        p=position.xy;
        n=normal;
        gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
      }`,
    fragmentShader:`
      uniform vec2 taille;
      uniform float temps,opacite,intensite,refletForce;
      uniform vec3 teinte,led;
      varying vec2 p;
      varying vec3 n;
      float bruit(vec2 q){
        vec3 v=fract(q.xyx*vec3(.1031,.1030,.0973));
        v+=dot(v,v.yzx+33.33);
        return fract((v.x+v.y)*v.z);
      }
      void main(){
        vec2 st=p/taille+.5;
        float bord=1.-max(0.,normalize(n).z);
        float reflet=refletForce*exp(-70.*pow(abs(st.x+.18*st.y-mod(temps*.52,1.8)+.25),2.));
        vec3 couleur=teinte;
        float alpha=mix(.72,.96,st.y);
        float y=st.y-.065;
        float largeur=.425;
        vec3 neon=led;
        #ifdef WTF
          vec2 fibre=mat2(1.,1.,-1.,1.)*p*19.;
          float trame=mod(floor(fibre.x)+floor(fibre.y),2.);
          couleur*=.65+.7*sin(3.14159*fract(mix(fibre.x,fibre.y,trame)));

        #elif defined(FRIGO)
          vec2 grille=p*4.;
          float graine=bruit(floor(grille));
          vec2 d=abs(fract(grille)-.5);
          float etoile=exp(-26.*length(d)-145.*min(d.x,d.y));
          couleur+=vec3(1.,.72,.58)*etoile*step(.78,graine)*pow(.5+.5*sin(temps*5.+graine*90.),5.)*4.;
        #elif defined(GLITCH)
          neon=mix(led,vec3(1.,.008,.42),smoothstep(.45,.55,st.x));
          neon*=1.-.68*step(.94,bruit(vec2(floor(temps*10.),floor(st.x*23.))));
        #endif
        #ifndef SIMPLE
          // Verre fumé. Les deux sources latérales simulent les projecteurs du stade.
          vec2 q=taille*.5-abs(p);
          float rayon=min(taille.y*.18,.15);
          vec2 coin=max(vec2(0.),rayon-q);
          float dBord=rayon-length(coin);
          float grain=bruit(floor(p*122.))-.5;
          float bande=st.y-.43-.085*st.x;
          float source=exp(-34.*bande*bande-13.*min(st.x,1.-st.x));
          couleur+=vec3(.78,.88,1.)*(.032+.073*st.y+.012*grain+.055*reflet+.46*source);
          alpha=.69+.16*st.y+.14*source;

          // Double arête polie et points spéculaires glissant le long du cadre.
          float poli=.3+.7*pow(.5+.5*sin(2.6*p.x+4.1*p.y),3.);
          float filet=1.-smoothstep(.004,.014,abs(dBord-.038));
          float levre=1.-smoothstep(.006,.027,dBord);
          float eclat=exp(-80.*q.y*q.y)*reflet;
          couleur=mix(couleur,vec3(.92,.94,1.)*poli,max(levre,.68*filet));
          couleur+=vec3(.95,.88,.78)*eclat;
          alpha=mix(alpha,1.,max(levre,filet));

          // Le ruban suit le bord inférieur, avec une âme blanche et un halo teinté.
          y=st.y-.026;
          largeur=.39;
          float fin=max(abs(st.x-.5)-largeur,0.)*taille.x;
          float r=length(vec2(fin,y*taille.y));
          float coeur=1.-smoothstep(.005,.014,r);
          float feu=exp(-r*17.);
          neon*=intensite;
          couleur=mix(couleur,neon,.9*feu);
          couleur+=neon*(.36+reflet)*feu+vec3(.76)*coeur*(.34+reflet);
          alpha=mix(alpha,1.,feu);
        #else
        couleur=mix(couleur,mix(vec3(.42,.62,1.),led,.28),bord*(.38+.62*reflet));
        float dist=length(vec2(max(abs(st.x-.5)-largeur,0.)*taille.x,y*taille.y));
        float trait=1.-smoothstep(.012,.024,dist);
        float halo=.24*exp(-dist*12.);
        couleur=mix(couleur,neon,trait+(1.-trait)*halo);
        alpha=mix(alpha,1.,max(bord,trait));
        #endif
        gl_FragColor=vec4(couleur,clamp(opacite*alpha,0.,1.));
        #include <colorspace_fragment>
      }`
  });
  plaque.add(new THREE.Mesh(new RoundedBoxGeometry(w,h,.3,6,Math.min(h*.18,.15)),verre));
  plaque.userData.temps=uniforme.temps;
  return plaque;
}
