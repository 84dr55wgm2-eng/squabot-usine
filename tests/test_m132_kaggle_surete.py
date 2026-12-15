import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from outils import kaggle_surete as k

REF = "exemple/atelier-labo"


def depot(tmp_path, **meta):
    p=tmp_path/"src";p.mkdir(exist_ok=True)
    (p/"source.py").write_text("print('essai ML local')\n")
    (p/"kernel-metadata.json").write_text(json.dumps({
        "id":REF,"title":"atelier-labo","code_file":"source.py","language":"python",
        "kernel_type":"script","is_private":True,"enable_internet":False,**meta}))
    return p


def reponse(**changes):
    return SimpleNamespace(**({
        "error":"","ref":REF,"version_number":4,"url":"https://www.kaggle.com/code/"+REF,
        "invalid_tags":[],"invalid_dataset_sources":[],"invalid_competition_sources":[],
        "invalid_kernel_sources":[],"invalid_model_sources":[],
    }|changes))


def port(reply=None, *, etat="COMPLETE"):
    a=Mock()
    a.owner="exemple"
    a.etat.return_value=etat
    a.pousser.return_value=reply if reply is not None else reponse()
    return a


def push(tmp_path,*, p=None, a=None, ticket="t1"):
    spec=p or k.plan(depot(tmp_path),REF)
    return k.pousser(a if a is not None else port(),spec,tmp_path/"journal",ticket,spec.sha256)


def test_etats_connus_seulement():
    assert k._etat(port(etat="QUEUED"), REF)=="QUEUED"
    for s in ["", None, 2, "ERROR: 404", "FAILED", "CANCELED", "Permission denied","not queued"]:
        assert k._etat(port(etat=s),REF)=="INCONNU"


@pytest.mark.parametrize("meta",[
    {"is_private":False},{"is_private":"true"},{"enable_internet":True},{"id_no":42},
    {"dataset_sources":["tiers/dataset"]},{"competition_sources":["competition"]},
    {"kernel_sources":["tiers/notebook"]},{"model_sources":["tiers/modele"]},
    {"title":"Un autre titre"},{"code_file":"../source.py"},{"machine_shape":"NvidiaTeslaP100"},
    {"enable_gpu":True},{"enable_tpu":True},
])
def test_manifest_rejette_variantes_non_autorisees(tmp_path,meta):
    with pytest.raises(k.Refus):
        k.plan(depot(tmp_path,**meta),REF)


def test_refuse_symlink(tmp_path):
    p=depot(tmp_path)
    q=tmp_path/"cible.py"
    q.write_text("print(1)")
    (p/"source.py").unlink()
    (p/"source.py").symlink_to(q)
    with pytest.raises(k.Refus,match="local"):
        k.plan(p,REF)


@pytest.mark.parametrize("etat",["QUEUED","RUNNING","NEW_SCRIPT","CANCEL_REQUESTED","INCONNU",None])
def test_gardien_ne_lance_pas_en_cas_de_doute(tmp_path,etat):
    a=port(etat=etat)
    with pytest.raises(k.Refus,match="non_terminal"):
        push(tmp_path,a=a)
    a.pousser.assert_not_called()


def test_verrou_et_recu_versionne_sans_doublon(tmp_path):
    a=port()
    x=push(tmp_path,a=a)
    assert x["etat"]=="ACCEPTE" and x["version"]==4
    assert push(tmp_path,a=a)["duplique"]
    assert a.pousser.call_count==1
    a.pousser.return_value=reponse(version_number=5)
    assert push(tmp_path,a=a,ticket="t2")["version"]==5
    assert [c.args[0] for c in a.etat.call_args_list]==[REF,REF+"/4",REF]


@pytest.mark.parametrize("changes",[
    {"version_number":None},{"version_number":0},{"version_number":True},
    {"ref":"exemple/autre"},{"error":"maximum batch sessions count reached"},
    {"url":"https://www.kaggle.com.exemple.invalid/code/"+REF},
    {"invalid_model_sources":["perdu"]},
])
def test_ack_incomplet_reste_incertain(tmp_path,changes):
    a=port(reponse(**changes))
    x=push(tmp_path,a=a)
    assert x["etat"]=="ENVOI_INCERTAIN" and x["version"] is None
    assert push(tmp_path,a=a)["duplique"]
    with pytest.raises(k.Refus,match="non_reconcilie"):
        push(tmp_path,a=a,ticket="t2")
    assert a.pousser.call_count==1


def test_timeout_ou_interruption_pas_de_retry(tmp_path):
    spec=k.plan(depot(tmp_path),REF)
    a=port()
    def interruption(dossier,timeout):
        assert (Path(dossier)/"source.py").read_bytes()==spec.code
        assert json.loads((Path(dossier)/"kernel-metadata.json").read_text())["is_private"] is True
        raises=KeyboardInterrupt()
        raise raises
    a.pousser.side_effect=interruption
    with pytest.raises(KeyboardInterrupt):
        push(tmp_path,a=a,p=spec)
    assert push(tmp_path,a=a,p=spec)["etat"]=="ENVOI_INCERTAIN"
    assert a.pousser.call_count==1


def test_timeout_transport_laisse_recu_incertain(tmp_path):
    a=port()
    a.pousser.side_effect=TimeoutError("ne doit pas se retrouver dans le journal")
    assert push(tmp_path,a=a)["etat"]=="ENVOI_INCERTAIN"
    assert "ne doit pas" not in next((tmp_path/"journal").glob("*.json")).read_text()


def test_pas_de_recu_ancien_ou_rejeu_charge_differente(tmp_path):
    a=port()
    p=k.plan(depot(tmp_path),REF)
    push(tmp_path,p=p,a=a)
    assert push(tmp_path,p=p,a=a,ticket="t2")["etat"]=="ENVOI_INCERTAIN"
    src=tmp_path/"src"/"source.py"
    src.write_text("print(2)\n")
    p2=k.plan(src.parent,REF)
    with pytest.raises(k.Refus,match="reutilise"):
        push(tmp_path,p=p2,a=a)


def test_refuse_proprietaire_ou_empreinte_inexacte(tmp_path):
    p=k.plan(depot(tmp_path),REF)
    a=port()
    with pytest.raises(k.Refus,match="empreinte"):
        k.pousser(a,p,tmp_path/"journal","t1","autre")
    a.owner="tiers"
    with pytest.raises(k.Refus,match="proprietaire"):
        push(tmp_path,a=a,p=p)
    a.etat.assert_not_called()
    a.pousser.assert_not_called()


def test_concurrence_refuse_avant_sdk(tmp_path):
    p=k.plan(depot(tmp_path),REF)
    a=port()
    with k.journal(tmp_path/"journal",REF):
        with pytest.raises(k.Refus,match="occupee"):
            push(tmp_path,p=p,a=a)
    a.pousser.assert_not_called()


def test_recu_classe_veritable_sdk_hors_reseau():
    mod=pytest.importorskip("kagglesdk.kernels.types.kernels_api_service")
    r=mod.ApiSaveKernelResponse()
    assert k._receipt_ok(r,REF) is None
    r.ref=REF; r.version_number=4; r.url="https://www.kaggle.com/code/"+REF
    assert k._receipt_ok(r,REF)==4


def test_sdk_absence_de_status_ne_certifie_pas_la_file():
    mod=pytest.importorskip("kagglesdk.kernels.types.kernels_api_service")
    enums=pytest.importorskip("kagglesdk.kernels.types.kernels_enums")
    port_=object.__new__(k.PortKaggle)
    port_.api=Mock()
    port_.enum=enums.KernelWorkerStatus
    valeur=mod.ApiGetKernelSessionStatusResponse()
    port_.api.kernels_status.return_value=valeur
    assert k._etat(port_,REF)=="QUEUED_OU_DEFAUT_SDK"
    valeur.status=enums.KernelWorkerStatus.COMPLETE
    assert k._etat(port_,REF)=="COMPLETE"
