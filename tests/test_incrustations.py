import cv2
import numpy as np

from squabot import incrustations as i


def sequence(kind):
    h,w=256,192
    r=np.random.default_rng(13)
    bg=cv2.GaussianBlur(r.integers(10,245,(h+80,w+80),dtype=np.uint8),(5,5),0)
    cv2.putText(bg,"DECO R",(30,104),cv2.FONT_HERSHEY_DUPLEX,.6,235,2)
    out=[]
    for n in range(16):
        dx,dy=(n*3,n*2) if kind!="fixe" else (0,0)
        im=bg[dy:dy+h,dx:dx+w].copy()
        if kind in {"titre","fixe"}:
            cv2.putText(im,"CATCH",(25,46),cv2.FONT_HERSHEY_DUPLEX,1.3,0,6)
            cv2.putText(im,"CATCH",(25,46),cv2.FONT_HERSHEY_DUPLEX,1.3,255,2)
        out.append(im)
    return out


def test_titre_fixe_sur_decor_mobile_sans_ocr():
    r=i.inspecter(sequence("titre"))
    assert r["etat"]=="observe"
    assert any(z["zone"][1]<.18 and z["zone"][3]<.25 for z in r["zones"])


def test_le_panneau_qui_bouge_avec_la_camera_n_est_pas_un_titre():
    r=i.inspecter(sequence("decor"))
    assert r["etat"]=="observe" and not r["zones"]


def test_plan_fixe_et_lecture_trop_courte_abstention():
    assert i.inspecter(sequence("fixe"))["etat"]=="non_evaluable"
    assert i.inspecter(sequence("titre")[:4])["etat"]=="non_evaluable"


def test_geometrie_petites_incrustations_traitees_sans_action_coupee():
    r,b=i.decider([(.10,.06,.42,.14)],[(.3,.40,.69,.69)])
    assert r=="effacer" and "delogo=x=" in i.filtre(r,b,720,1280)


def test_geometrie_recadre_le_titre_puis_preserve_le_sujet():
    z=(.0,.0,.95,.18); a=(.18,.28,.7,.92)
    acte,b=i.decider([z],[a])
    assert acte=="recadrer" and b[1]>=.19 and i.contient(b,a)
    assert not i.touche(b,z) and i.filtre(acte,b,720,1280).startswith("crop=")


def test_pas_de_remede_dangereux_ni_de_deviner_ou_est_le_sujet():
    assert i.decider([(.1,.21,.9,.54)],[(.33,.35,.57,.76)])[0]=="ecarter"
    assert i.decider([(.1,.2,.8,.35)])[0]=="revoir"
    assert i.decider([(.10,.04,.50,.15)],[(0,0,1,1)])[0]=="ecarter"


def test_application_liee_au_hash_au_temps_et_aux_droits():
    z=[(.10,.06,.42,.14)]
    r=dict(etat="observe",duree=10.,sha256="a"*64,zones=[{"zone":z[0]}])
    p=dict(sha256=r["sha256"],edition_autorisee=True,nature="titre-editeur",zones=z,
           actions=[(.3,.4,.6,.6)],intervalle=[0,5])
    assert i.decision_preuve(r,p,1,4)[0]=="effacer"
    assert i.decision_preuve(r,p,1,6)[0]=="revoir"
    assert i.decision_preuve(r,dict(p,sha256="b"*64),1,4)[0]=="revoir"
    assert i.decision_preuve(r,dict(p,edition_autorisee=False),1,4)[0]=="revoir"
    assert i.decision_preuve(r,dict(p,nature="logo"),1,4)[0]=="revoir"
    assert i.decision_preuve(dict(r,zones=[]),p,1,4)[0]=="revoir"


def test_avis_confirme_et_reparation_bornee_hors_youtube():
    from squabot import verdict
    v={}
    q=dict(gravite="moyen",contre_verification="confirmee",
           quoi="(IA) Le titre de la source reste affiché pendant toute la vidéo.")
    m=i.motif_ia([q])
    assert m
    assert not i.motif_ia([dict(q,quoi="(IA) Pas de titre de la source affiché pendant toute la vidéo.")])
    assert not i.motif_ia([dict(q,quoi="(IA) Le titre est affiché en haut de chaque plan.")])
    assert not i.motif_ia([dict(q,contre_verification="indeterminee")])
    assert verdict.jeter(v,"contrôle auto : "+m,"fabrique",cle="statut_force")=="a_fabriquer"
    assert v["reparations"]==1
    assert verdict.jeter(v,"contrôle auto : "+m,"fabrique",cle="statut_force")=="garde"
    assert verdict.decider({},"contrôle auto : "+m,"programmee")=="garde"
    assert verdict.decider({"youtube_id":"pub"},"contrôle auto : "+m,"fabrique")=="garde"


def test_cache_identifie_octets_et_video_synthetique(tmp_path):
    p=tmp_path/"synt.avi"; ims=sequence("titre"); h,w=ims[0].shape
    e=cv2.VideoWriter(str(p),cv2.VideoWriter_fourcc(*"MJPG"),8,(w,h))
    assert e.isOpened()
    for im in ims:e.write(cv2.cvtColor(im,cv2.COLOR_GRAY2BGR))
    e.release()
    r=i.analyser(p)
    assert len(r["sha256"])==64 and r["images"]==16
    assert r["etat"]=="observe" and r["zones"]


def test_vrai_filtre_ffmpeg_crop_et_effacement(tmp_path):
    import subprocess
    from PIL import Image
    h,w=240,192
    src=np.full((h,w,3),125,np.uint8)
    src[9:26,24:65]=249
    src[95:150,70:128]=10
    f=tmp_path/"source.png";Image.fromarray(src).save(f)
    for action,b in (("effacer",(.10,.025,.36,.13)),("recadrer",(0.,.17,1.,1.))):
        dst=tmp_path/(action+".png")
        subprocess.run(["ffmpeg","-v","error","-y","-threads","1","-filter_threads","1",
                        "-i",str(f),"-vf",i.filtre(action,b,w,h),"-frames:v","1",str(dst)],check=True)
        got=np.asarray(Image.open(dst).convert("RGB"))
        assert got.max()<150
        assert np.count_nonzero(got[:,:,0]<30)>=3100
        if action=="effacer":
            assert got.shape==src.shape
            assert np.max(np.abs(got[90:].astype(int)-src[90:].astype(int)))<=3
        else:
            assert got.shape==(198,192,3)


def test_du_vu_au_plan_recadre_ou_ecarte(tmp_path, monkeypatch):
    """Un vrai fichier OCR au bon emplacement, un vrai MP4, le suivi contrôlé."""
    import json
    from squabot import fabrique as f, passages, suivi, config

    srcid = "100184"
    url = "https://example.test/video/" + srcid
    cache = tmp_path / "cache"
    d = cache / ("x_" + srcid)
    d.mkdir(parents=True)
    src = d / (srcid + "_1.mp4")
    vus = tmp_path / "data" / "x" / "vus" / srcid
    vus.mkdir(parents=True)

    ims = sequence("decor")
    h,w = ims[0].shape
    enc = cv2.VideoWriter(str(src),cv2.VideoWriter_fourcc(*"mp4v"),10,(w,h))
    assert enc.isOpened()
    for im in ims:
        img = cv2.cvtColor(im,cv2.COLOR_GRAY2BGR)
        cv2.putText(img,"COURSE FINALE",(9,44),cv2.FONT_HERSHEY_DUPLEX,.72,(0,0,0),6)
        cv2.putText(img,"COURSE FINALE",(9,44),cv2.FONT_HERSHEY_DUPLEX,.72,(255,255,255),2)
        cv2.rectangle(img,(69,100),(115,164),(25,190,28),-1)
        for _ in range(4):
            enc.write(img)
    enc.release()

    vu = {"url":url,"medias":[{"n":1,"type":"video","fichier":src.name,"duree":6.4,
          "textes_ecran":[{"t":t,"pos":[.49,.145],"texte":s} for t,s in
                         ((0,"COURSE FINALE"),(2,"COURSEFINALE"),(4,"COURSE FINA1E"))]}]}
    (vus / "vu.json").write_text(json.dumps(vu))
    monkeypatch.setenv(i.FLAG,"appliquer")
    monkeypatch.setattr(config,"RACINE",tmp_path)
    monkeypatch.setattr(f,"W",180)
    monkeypatch.setattr(f,"H",320)
    monkeypatch.setattr(f,"DEJA_VU",{})
    monkeypatch.setattr(f,"ORIGINE",{})
    monkeypatch.setattr(f,"coupes",lambda *a: [])
    monkeypatch.setattr(f,"debut_net",lambda _,d,__: d)
    monkeypatch.setattr(passages,"corriger",lambda *a,**k: (float(a[1]),None))
    monkeypatch.setattr(passages,"zones_effacees",lambda *a,**k: [])
    monkeypatch.setattr(passages,"flou_bande",lambda *a,**k: "")
    monkeypatch.setattr(f,"bords_noirs",lambda *a: None)
    def piste(y):
        def lire(_f,_d,duree,par_seconde,**_k):
            ts = [j/par_seconde for j in range(int(duree*par_seconde))]
            pts = [(t,.48,y,.2,.20,.90) for t in ts]
            return {"instants":ts,"pistes":[{"classe":"personne","points":pts}],"coupes":[]}
        return lire
    monkeypatch.setattr(suivi,"suivre",piste(.55))
    vis = {"x":url,"debut":0,"centre":[.5,.5],"rythme":False}
    out = f.preparer_clip(vis,cache,2.0)
    assert out and "_titre" in out["clip"]
    assert f.ORIGINE[out["clip"]] == (str(src),0.)
    cap = cv2.VideoCapture(out["clip"])
    ok,im = cap.read()
    cap.release()
    assert ok
    b,g,r = cv2.split(im.astype(np.int16))
    assert np.count_nonzero((g > 100) & (g - np.maximum(r,b) > 70)) > 1300
    f.DEJA_VU.clear()
    monkeypatch.setattr(suivi,"suivre",piste(.20))
    assert f.preparer_clip(vis,cache,2.0) is None
    assert not f.DEJA_VU.get(str(src))
    f.DEJA_VU.clear()
    monkeypatch.setattr(suivi,"suivre",lambda *a,**k: None)
    assert f.preparer_clip(vis,cache,2.0) is None

    # Même candidat visuel, mais un « vu » d'une autre source : pas de recadrage hérité.
    vu["url"] = "https://example.test/video/other"
    (vus / "vu.json").write_text(json.dumps(vu))
    out = f.preparer_clip(vis,cache,2.0)
    assert out and "_titre" not in out["clip"]


def test_veille_ne_fait_pas_d_un_panneau_mobile_un_titre():
    obs = {"textes_ecran":[{"t":t,"pos":[.5,.1],"texte":"LEGENDES DU SPORT"} for t in (0,2)]}
    pistes = i.indices_veille(obs)
    assert pistes == ((.5,.1),)
    assert not i.zone_veille(i.inspecter(sequence("decor")), pistes)
    assert not i.indices_veille({"textes_ecran":[{"t":0,"pos":[.5,.1],"texte":"LEGENDES DU SPORT"}]})
