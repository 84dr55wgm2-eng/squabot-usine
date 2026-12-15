async duree => {
    await document.fonts.ready;
    const tl = window.__timelines.root;
    const elements = document.querySelectorAll(".titre,.carton,.fic,.cpt,.sco,.sous");
    const boites = {};
    for (let i = 0; i < duree * 30; ++i) {
        tl.seek(i / 30, false);
        for (const e of elements) {
            if (+getComputedStyle(e).opacity === 0 || !e.getClientRects().length) continue;
            const b = boites[e.id] ??= [i / 30, 0, Infinity, Infinity, -Infinity, -Infinity];
            b[1] = (i + 1) / 30;
            // Les lettres animées peuvent sortir du conteneur du titre.
            const enfants = e.querySelectorAll("*");
            const noeuds = e.matches(".titre,.sous") && enfants.length ? enfants : [e, ...enfants];
            for (const n of noeuds) {
                for (const r of n.getClientRects()) {
                    b[2] = Math.min(b[2], Math.floor(r.left));
                    b[3] = Math.min(b[3], Math.floor(r.top));
                    b[4] = Math.max(b[4], Math.ceil(r.right));
                    b[5] = Math.max(b[5], Math.ceil(r.bottom));
                }
            }
        }
    }
    return boites;
}
