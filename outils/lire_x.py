"""Lire un post 𝕏 (texte, article long, médias, post cité) sans compte ni clé, via l'API publique de FxEmbed
(github.com/FxEmbed/FxEmbed, licence MIT) : https://api.fxtwitter.com/<compte>/status/<id>.

    python outils/lire_x.py <lien x.com> [--json]
"""
import json, re, sys, urllib.request


def lire(url):
    m = re.search(r"(?:x|twitter)\.com/([^/]+)/status/(\d+)", url)
    if not m: raise SystemExit("lien 𝕏 attendu : https://x.com/<compte>/status/<id>")
    req = urllib.request.Request(f"https://api.fxtwitter.com/{m[1]}/status/{m[2]}", headers={"User-Agent": "squabot-lecteur"})
    return json.load(urllib.request.urlopen(req, timeout=30))["tweet"]


def texte(t, n=0):
    a = t.get("author") or {}
    out = [f"{'  ' * n}@{a.get('screen_name')} ({a.get('name')}) — {t.get('created_at')} — {t.get('views')} vues, "
           f"{t.get('likes')} j'aime, {t.get('bookmarks')} enregistrements", (t.get("text") or "")]
    art = t.get("article")
    if art:
        out.append(f"\n# {art.get('title')}\n")
        for b in (art.get("content") or {}).get("blocks") or []:
            if b.get("text", "").strip(): out.append(("## " if b.get("type", "").startswith("header") else "- " if "list" in b.get("type", "") else "") + b["text"])
    for x in ((t.get("media") or {}).get("all") or []):
        out.append(f"[{x.get('type')}] {x.get('url')}")
    if t.get("quote"): out.append("\n> post cité :\n" + texte(t["quote"], n + 1))
    return "\n".join(out)


if __name__ == "__main__":
    t = lire(sys.argv[1])
    print(json.dumps(t, ensure_ascii=False, indent=1) if "--json" in sys.argv else texte(t))
