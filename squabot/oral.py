"""Texte écrit -> texte « à dire » : on parle comme on parle vraiment (registre jeune), et on corrige ce que les voix
de synthèse prononcent mal (lettres muettes). Les sous-titres gardent le texte écrit ; seule la voix lit ceci."""
import re

# (motif, remplacement) appliqués dans l'ordre, insensibles à la casse ; \b = limite de mot
FR_PRONONCIATION = [                      # pour toutes les voix et tous les registres
    (r"\battends\b", "attend"), (r"\bentends\b", "entend"), (r"\bprends\b", "prend"), (r"\bcomprends\b", "comprend"),
    (r"\bvends\b", "vend"), (r"\bréponds\b", "répond"), (r"\bdescends\b", "descend"), (r"\bdéfends\b", "défend"),
    (r"\bmets\b", "met"), (r"\bsais\b", "sai"), (r"\bfais\b", "fai"), (r"\bvais\b", "vai"),
    (r"\bplus\s+(?=jamais|rien|personne|du tout)", "plu "),
    (r"\bmétéos\b", "météo"), (r"\bvidéos\b", "vidéo"), (r"\bpromos\b", "promo"), (r"\bphotos\b", "photo"), (r"\bautos\b", "auto"),
    (r"\bouragans?\b", "ou-ragan"), (r"\bmotos\b", "moto"), (r"\bradios\b", "radio"), (r"\bcadeaux\b", "cadeau"), (r"\bniveaux\b", "niveau"),
]

# Lettres françaises pour épeler les sigles (« GTA » se dit « gé-té-a ») ; sigles qui se lisent comme un mot, à garder
LETTRES = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", ["a", "bé", "cé", "dé", "e", "èf", "gé", "ache", "i", "ji", "ka", "èl", "èm",
                                                   "èn", "o", "pé", "ku", "èr", "èss", "té", "u", "vé", "double-vé", "ix", "i grec", "zèd"]))
SIGLES_MOTS = {"NASA", "OTAN", "ONU", "UNESCO", "OVNI", "SIDA", "COVID", "FIFA", "UEFA", "NATO", "RAM", "LOL", "GIF", "PIN", "OK"}
UNITES = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize",
          "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
DIZAINES = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante", 8: "quatre-vingt"}


def nombre_fr(n):
    """Entier en lettres (français de France), jusqu'aux milliards."""
    if n < 20: return UNITES[n]
    if n < 100:
        d, u = divmod(n, 10)
        if d in (7, 9): return DIZAINES[d - 1] + ("-et-" if n == 71 else "-") + UNITES[10 + u]
        base = DIZAINES[d]
        if u == 0: return base + ("s" if d == 8 else "")
        return base + ("-et-" if u == 1 and d != 8 else "-") + UNITES[u]
    for taille, nom in ((10**9, "milliard"), (10**6, "million"), (1000, "mille"), (100, "cent")):
        if n >= taille:
            q, r = divmod(n, taille)
            if nom in ("mille", "cent"):
                tq = nombre_fr(q)
                if nom == "mille" and tq.endswith("cents"): tq = tq[:-1]          # « six cent mille », pas « six cents mille »
                tete = "" if q == 1 else tq + " "
                mot = tete + nom + ("s" if nom == "cent" and q > 1 and r == 0 else "")
            else:
                mot = nombre_fr(q) + " " + nom + ("s" if q > 1 else "")
            return mot + ("" if r == 0 else " " + nombre_fr(r))
    return str(n)


def lisible(texte):
    """Ce qu'une voix de synthèse lit mal : sigles épelés, nombres en lettres (sauf années), « 600 000 $ », « 3e »."""
    def sigle(m):
        s = m.group(0)
        return s if s in SIGLES_MOTS else "-".join(LETTRES[c] for c in s)
    t = re.sub(r"\b([A-Z]{1,4})(\d+)\b", lambda m: "-".join(LETTRES[c] for c in m.group(1)) + " " + m.group(2), texte)  # PS5
    t = re.sub(r"\b[A-Z]{2,5}\b", sigle, t)
    t = re.sub(r"(\d)[  ](?=\d{3}\b)", r"\1", t)                      # 600 000 -> 600000
    t = re.sub(r"(\d+)\s*\$", lambda m: m.group(1) + " dollars", t)
    t = re.sub(r"(\d+)\s*€", lambda m: m.group(1) + " euros", t)
    t = re.sub(r"\b(\d+)(?:e|ème)\b", lambda m: ("premier" if m.group(1) == "1" else nombre_fr(int(m.group(1))).rstrip("e") + "ième"), t)
    def nb(m):
        n = int(m.group(0))
        return m.group(0) if 1000 <= n <= 2099 else nombre_fr(n)               # années : la voix les lit bien
    return re.sub(r"\b\d+\b", nb, t)
FR_JEUNE = [
    (r"\bje ne sais pas\b", "j'sais pas"), (r"\bje ne\b", "j'"), (r"\bne\s+(?=\w+\s+(pas|plus|jamais|rien|personne)\b)", ""),
    (r"\bn'(?=\w+\s+(pas|plus|jamais|rien|personne)\b)", ""),
    (r"\bpersonne ne\b", "personne"), (r"\brien ne\b", "rien"),
    (r"\bil y a\b", "y a"), (r"\bil n'y a\b", "y a"), (r"\bje suis\b", "j'suis"), (r"\btu es\b", "t'es"), (r"\btu as\b", "t'as"),
    (r"\bje te\b", "j'te"), (r"\bje me\b", "j'me"), (r"\bje le\b", "j'le"), (r"\bce que\b", "c'que"), (r"\bparce que\b", "pasque"),
    (r"\bde l'", "d'l'"), (r"\bde le\b", "du"), (r"\bque tu\b", "qu'tu"), (r"\bpeut-être\b", "p't-être"),
    (r"\bje\s+(?=[bcdfghjklmnpqrstvwxz])", "j'"), (r"\bcelui-là\b", "c'lui-là"), (r"\bpetit\b", "p'tit"), (r"\bpetite\b", "p'tite"),
]
EN_JEUNE = [
    (r"\bgoing to\b", "gonna"), (r"\bwant to\b", "wanna"), (r"\bgot to\b", "gotta"), (r"\bkind of\b", "kinda"),
    (r"\bsort of\b", "sorta"), (r"\bout of\b", "outta"), (r"\bdo not\b", "don't"), (r"\bcannot\b", "can't"), (r"\bit is\b", "it's"),
    (r"\bthat is\b", "that's"), (r"\bthey are\b", "they're"), (r"\byou are\b", "you're"), (r"\bI am\b", "I'm"), (r"\bdid not\b", "didn't"),
    (r"\bwas not\b", "wasn't"), (r"\bwould have\b", "would've"), (r"\bcould have\b", "could've"), (r"\bshould have\b", "should've"),
]
ES_JEUNE = [
    (r"\bpara el\b", "pa'l"), (r"\bpara\b", "pa'"), (r"\btodo el\b", "to' el"), (r"\bestá\b", "'tá"), (r"\bestás\b", "'tás"),
    (r"\bnada\b", "na'"), (r"\bpues\b", "pos"), (r"\bmuy\b", "re" ),
]
ES_JEUNE_AR = ES_JEUNE                      # « re » (très) est surtout argentin ; retiré ailleurs ci-dessous
REGLES = {"fr": (FR_PRONONCIATION, FR_JEUNE), "en": ([], EN_JEUNE), "es": ([], [r for r in ES_JEUNE if r[1] != "re"])}


def _appliquer(texte, regles):
    for motif, remp in regles:
        def r(m, remp=remp):
            s = m.group(0)
            out = re.sub(motif, remp, s, flags=re.I) if "\\" in remp else remp
            return out[0].upper() + out[1:] if s[:1].isupper() and out else out
        texte = re.sub(motif, r, texte, flags=re.I)
    return re.sub(r"'\s+", "'", texte)


def noms_etrangers(langue="fr", extra=None):
    """04/12 (créateur : « Al-Nassr se dit Al-Nasser ») : noms étrangers → comment on les dit en français.
    Dictionnaire commun (data/prononciation.yaml, données privées) + ceux du script (v["prononciation"], écrits par le
    rédacteur). Le plus long d'abord ; seule la voix les lit ainsi, les sous-titres gardent l'orthographe."""
    d = {}
    try:
        import yaml
        from . import config
        f = config.RACINE / "data" / "prononciation.yaml"
        if f.exists(): d.update((yaml.safe_load(f.read_text()) or {}).get(langue) or {})
    except Exception as e:
        print("  dictionnaire de prononciation illisible :", e, flush=True)
    d.update({k: v for k, v in (extra or {}).items() if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip()})
    return dict(sorted(d.items(), key=lambda kv: -len(kv[0])))


def prononcer(texte, langue="fr", extra=None):
    for ecrit, dit in noms_etrangers(langue, extra).items():
        texte = re.sub(r"(?<![\w-])" + re.escape(ecrit) + r"(?![\w-])", lambda m, dit=dit: dit, texte, flags=re.I)
    return texte


def a_dire(texte, langue="fr", registre="jeune", accent=None, prononciation_extra=None):
    prononciation, jeune = REGLES.get(langue, ([], []))
    if langue == "es" and accent == "es-AR": jeune = ES_JEUNE_AR
    texte = prononcer(texte, langue, prononciation_extra)        # avant les sigles : « PSG » du dictionnaire passe d'abord
    t = lisible(texte) if langue == "fr" else texte
    t = _appliquer(t, prononciation)
    if registre == "jeune": t = _appliquer(t, jeune)
    return t


# Indication d'émotion par phrase (VoxCPM2) : déduite de la ponctuation et des mots, pour que le ton ne retombe pas
def emotion(phrase, registre="jeune"):
    p = phrase.strip()
    if registre == "pose": return "calm, intriguing, slow"
    if p.endswith("?"): return "curious, surprised, rising intonation"
    if p.endswith("!"): return "excited, energetic"
    if re.search(r"\b(pire|incroyable|dingue|fou|folle|jamais|personne|insane|crazy|wild|locura|nadie)\b", p, re.I):
        return "amazed, emphatic, energetic"
    if p.endswith("…") or p.endswith("..."): return "suspenseful, teasing"
    return "lively, friendly, smiling"


def phrases(texte):
    """Découpe en phrases ; une question très courte (« Et le pire ? ») reste collée à sa réponse : pas de blanc."""
    brut = [x.strip() for x in re.split(r"(?<=[.!?…])\s+|\n+", texte) if x.strip()]
    out = []
    for x in brut:
        if out and len(out[-1].split()) <= 4 and out[-1].endswith(("?", "…", "...")):
            lien = ", c'est que " if re.match(r"(et )?le (pire|plus|truc|problème|souci)", out[-1], re.I) and not re.match(r"c'est", x, re.I) else ", "
            out[-1] = out[-1].rstrip("?….").rstrip() + lien + x[0].lower() + x[1:]
        else:
            out.append(x)
    return out


def resserrer(wav_entree, wav_sortie, pause_max=0.22):
    """Raccourcit les longs silences à `pause_max` s, sans jamais rogner une syllabe douce : seuil bas (-50 dB),
    et on garde 80 ms avant la première syllabe et 150 ms après la dernière (les fins de phrase ne sont plus coupées)."""
    import subprocess
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav_entree), "-af",
                    f"silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.08:"
                    f"stop_periods=-1:stop_duration={pause_max + 0.1}:stop_threshold=-50dB:stop_silence={pause_max},"
                    "areverse,silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.15,areverse",
                    str(wav_sortie)], check=True)
