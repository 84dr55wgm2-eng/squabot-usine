"""17/12 : les trois clients (page Cloudflare = appli iPhone, docs/app, APK) lisent la table des médias chiffrés de l'état."""
from pathlib import Path
ICI = Path(__file__).resolve().parents[1]


def test_clients_dechiffrent_les_medias():
    page = (ICI / "cloudflare/page.html").read_text(); app = (ICI / "docs/app/index.html").read_text()
    depot = (ICI / "android/app/src/main/java/fr/squabot/app/Depot.kt").read_text()
    for src in (page, app):
        assert "E.medias" in src and "AES-GCM" in src and "createObjectURL" in src and "chargerMedias()" in src
    assert 'media("v/"' in page                                    # l'aperçu vidéo se déchiffre aussi
    assert 'optJSONObject("medias")' in depot and "dechiffrerOctets" in depot and '.endsWith(".bin")' in depot
    main = (ICI / "android/app/src/main/java/fr/squabot/app/MainActivity.kt").read_text()
    assert main.count("Depot.chargeur(LocalContext.current)") == 2
