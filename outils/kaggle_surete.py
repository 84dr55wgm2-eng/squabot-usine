"""Atelier Kaggle isolé : plan local, état typé, une poussée avec reçu vérifiable.

Ne supprime ni n'annule de session ; ne change aucun workflow. Pas de retry
d'envoi. CLI de laboratoire Linux (flock), pas de service de production.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import argparse
import fcntl
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit


VERSIONS = {"kaggle": "2.2.5", "kagglesdk": "0.1.38"}
REF = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}/[a-z0-9][a-z0-9-]{0,95}\Z")
TICKET = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
COMPLETS = {"COMPLETE", "ERROR", "CANCEL_ACKNOWLEDGED"}
ACTIFS = {"QUEUED", "QUEUED_OU_DEFAUT_SDK", "RUNNING", "NEW_SCRIPT", "CANCEL_REQUESTED"}
SOURCES = ("dataset_sources", "competition_sources", "kernel_sources", "model_sources")
MAX_CODE = 500_000


class Refus(Exception):
    """Code court destiné aux journaux, jamais du texte de transport/secret."""


@dataclass(frozen=True)
class Plan:
    ref: str
    meta: dict
    nom: str
    code: bytes
    sha256: str
    gpu: bool


def _conforme_ref(ref):
    if not isinstance(ref, str) or not REF.fullmatch(ref):
        raise Refus("reference_invalide")
    return ref


def _fichier(path, plafond):
    if path.is_symlink() or not path.is_file():
        raise Refus("fichier_local_invalide")
    with path.open("rb") as f:
        raw = f.read(plafond+1)
    if len(raw) > plafond:
        raise Refus("fichier_local_trop_gros")
    return raw


def plan(dossier, ref, *, gpu=False):
    ref = _conforme_ref(ref)
    racine = Path(dossier).resolve(strict=True)
    meta = json.loads(_fichier(racine/"kernel-metadata.json", 16_000))
    if not isinstance(meta, dict) or meta.get("id") != ref or "id_no" in meta:
        raise Refus("reference_metadata_inexacte")
    if meta.get("is_private") is not True or meta.get("enable_internet") is not False:
        raise Refus("notebook_prive_hors_internet_requis")
    if any(meta.get(k, []) != [] for k in SOURCES):
        raise Refus("source_externe_non_autorisee")
    if (meta.get("enable_tpu", False) is not False or meta.get("machine_shape")
            or meta.get("enable_gpu", False) is not gpu):
        raise Refus("accelerateur_non_concordant")
    if meta.get("language") != "python" or meta.get("kernel_type") not in {"script", "notebook"}:
        raise Refus("format_non_couvert")
    title = meta.get("title")
    # Pas de résolution approximative du slug : profil de labo contraint.
    if (not isinstance(title,str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{4,95}", title)
            or title != ref.split("/")[1]):
        raise Refus("titre_slug_non_concordants")
    nom = meta.get("code_file")
    extension = ".py" if meta["kernel_type"] == "script" else ".ipynb"
    if (not isinstance(nom,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}",nom)
            or not nom.endswith(extension)):
        raise Refus("nom_code_non_local")
    code = _fichier(racine/nom,MAX_CODE)
    if not code:
        raise Refus("code_vide")
    doc = code.decode("utf-8")
    if extension == ".ipynb":
        nb = json.loads(doc)
        if not isinstance(nb, dict) or not isinstance(nb.get("cells"),list) or any(
            not isinstance(c,dict) or c.get("outputs") or c.get("attachments") for c in nb["cells"]
        ):
            raise Refus("notebook_avec_sorties_ou_pieces")
    # Liste fermée : ignorer les options SDK non examinées, sans jamais faire
    # passer un accélérateur implicite, une source distante ou un autre id.
    meta = {"id": ref, "title": title, "code_file": nom, "language": "python",
            "kernel_type": meta["kernel_type"], "is_private": True, "enable_gpu": gpu,
            "enable_tpu": False, "enable_internet": False, **{k: [] for k in SOURCES}}
    canon = json.dumps(meta,sort_keys=True,separators=(",",":")).encode()
    sha256 = hashlib.sha256(canon+b"\0"+code).hexdigest()
    return Plan(ref, meta, nom, code, sha256, gpu)


def _etat(client, ref):
    try:
        s = client.etat(ref)
    except (OSError, ValueError, RuntimeError):
        return "INCONNU"
    return s if isinstance(s,str) and s in (ACTIFS | COMPLETS) else "INCONNU"


class PortKaggle:
    def __init__(self):
        if any(metadata.version(k) != v for k,v in VERSIONS.items()):
            raise Refus("version_sdk_non_epinglee")
        from kaggle.api.kaggle_api_extended import KaggleApi
        from kagglesdk.kernels.types.kernels_enums import KernelWorkerStatus
        self.api = KaggleApi()
        self.api.authenticate()
        self.owner = self.api.get_config_value(self.api.CONFIG_NAME_USER)
        self.enum = KernelWorkerStatus

    def etat(self, ref):
        r = self.api.kernels_status(ref)
        s = r.status
        if not isinstance(s,self.enum):
            return "INCONNU"
        # SDK 0.1.38 préinitialise status à QUEUED même si le champ réseau
        # n'est pas renseigné. On ne peut donc pas certifier cette distinction.
        return "QUEUED_OU_DEFAUT_SDK" if s.name == "QUEUED" else s.name

    def pousser(self, dossier, timeout):
        return self.api.kernels_push(str(dossier), timeout=str(timeout), no_run=False)


def _receipt_ok(r, ref):
    try:
        version = r.version_number
        error = r.error
        # Un reçu incomplet n'est jamais une réussite.
        if error or r.ref != ref or type(version) is not int or version < 1:
            return None
        champs = ("invalid_tags", "invalid_dataset_sources","invalid_competition_sources",
                  "invalid_kernel_sources", "invalid_model_sources")
        if any(getattr(r,name) for name in champs):
            return None
        url = urlsplit(r.url)
        if (url.scheme, url.netloc, url.path.rstrip("/")) != ("https", "www.kaggle.com", "/code/"+ref) and (
            url.scheme, url.netloc, url.path.rstrip("/")) != ("https", "kaggle.com", "/code/"+ref):
            return None
        return version
    except (AttributeError, TypeError, ValueError):
        return None


def _enregistrer(f, l):
    fd, tmp = tempfile.mkstemp(dir=f.parent,prefix=".stage-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            json.dump(l,out,sort_keys=True)
            out.flush(); os.fsync(out.fileno())
        os.replace(tmp,f)
        # Le fichier et son changement de nom doivent survivre à un crash.
        fd_dir=os.open(f.parent,os.O_DIRECTORY|os.O_RDONLY)
        try: os.fsync(fd_dir)
        finally: os.close(fd_dir)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


@contextmanager
def journal(dossier,ref):
    d=Path(dossier)
    d.mkdir(mode=0o700,parents=False,exist_ok=True)
    if d.is_symlink() or d.stat().st_mode & 0o077:
        raise Refus("journal_prive_requis")
    name=hashlib.sha256(ref.encode()).hexdigest()
    path=d/(name+".json")
    if path.is_symlink():
        raise Refus("journal_non_local")
    fd=os.open(d/(name+".lock"),os.O_CREAT|os.O_NOFOLLOW|os.O_RDWR,0o600)
    try:
        try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise Refus("reservation_occupee") from None
        data=(json.loads(_fichier(path,128_000)) if path.exists() else {"dernier":None,"reçus":{}})
        yield path,data
    finally:
        os.close(fd)


def pousser(client, p, dossier_journal, ticket, empreinte, *, timeout=180):
    if not isinstance(ticket,str) or not TICKET.fullmatch(ticket) or empreinte != p.sha256:
        raise Refus("ticket_ou_empreinte_incorrect")
    if type(timeout) is not int or not 10 <= timeout <= 900:
        raise Refus("plafond_execution_invalide")
    if client.owner != p.ref.split("/")[0]:
        raise Refus("proprietaire_non_confirme")
    with journal(dossier_journal,p.ref) as (path,l):
        rec=l["reçus"]
        if ticket in rec:
            x=rec[ticket]
            if x["sha256"] != empreinte:
                raise Refus("ticket_reutilise_avec_autre_charge")
            return dict(x,duplique=True)
        if len(rec) >= 200:
            raise Refus("journal_plein_revue_requise")
        ancien=l["dernier"]
        ancienne_version = 0
        if ancien is not None:
            x=rec[ancien]
            if (x["etat"] != "ACCEPTE" or type(x.get("version")) is not int
                    or _etat(client,p.ref+"/"+str(x["version"])) not in COMPLETS):
                raise Refus("precedent_non_reconcilie")
            ancienne_version = x["version"]
        # Un accès refusé, état inconnu ou notebook introuvable ne prouvent pas
        # qu'un slug est disponible. Même pour un nouveau ticket : aucune devinette.
        if _etat(client,p.ref) not in COMPLETS:
            raise Refus("dernier_etat_non_terminal_verifie")
        with tempfile.TemporaryDirectory() as stage:
            d=Path(stage)
            (d/"kernel-metadata.json").write_text(json.dumps(p.meta),encoding="utf-8")
            (d/p.nom).write_bytes(p.code)
            x={"etat":"ENVOI_INCERTAIN","version":None,"sha256":empreinte}
            rec[ticket]=x
            l["dernier"]=ticket
            _enregistrer(path,l)  # avant le réseau ; un crash ne déclenchera pas de doublon
            try:
                r=client.pousser(d,timeout)
                version=_receipt_ok(r,p.ref)
            except Exception:
                version=None
            if version is not None and version > ancienne_version:
                x.update(etat="ACCEPTE",version=version)
                _enregistrer(path,l)
            return dict(x,duplique=False)


def cli():
    p=argparse.ArgumentParser(description=__doc__)
    s=p.add_subparsers(dest="mode",required=True)
    for action in ("plan","pousser"):
        c=s.add_parser(action)
        c.add_argument("dossier",type=Path)
        c.add_argument("--ref",required=True)
        c.add_argument("--gpu",action="store_true")
        if action=="pousser":
            c.add_argument("--journal",type=Path,required=True)
            c.add_argument("--ticket",required=True)
            c.add_argument("--empreinte",required=True)
            c.add_argument("--timeout",type=int,default=180)
            c.add_argument("--appliquer",action="store_true",required=True)
    c=s.add_parser("etat")
    c.add_argument("--ref",required=True)
    c.add_argument("--version",type=int)
    args=p.parse_args()
    try:
        if args.mode=="etat":
            ref=_conforme_ref(args.ref)
            if args.version is not None and args.version < 1:
                raise Refus("version_invalide")
            src=ref+("/"+str(args.version) if args.version is not None else "")
            etat=_etat(PortKaggle(),src)
            print(json.dumps({"etat":etat,"version_demandee":args.version}))
            return 0 if etat!="INCONNU" else 2
        spec=plan(args.dossier,args.ref,gpu=args.gpu)
        if args.mode=="plan":
            print(json.dumps({"sha256":spec.sha256,"gpu":spec.gpu,"etat":"PLAN_LOCAL"}))
            return 0
        if args.empreinte != spec.sha256:
            raise Refus("ticket_ou_empreinte_incorrect")
        rec=pousser(PortKaggle(),spec,args.journal,args.ticket,args.empreinte,timeout=args.timeout)
        print(json.dumps(rec))
        return 0 if rec["etat"]=="ACCEPTE" else 3
    except Refus as e:
        print(json.dumps({"etat":"ARRET_SANS_NOUVEL_ENVOI","raison":str(e)}))
        return 2
    except Exception:
        print(json.dumps({"etat":"ARRET","raison":"erreur_locale_ou_sdk_sans_reprise_automatique"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(cli())
