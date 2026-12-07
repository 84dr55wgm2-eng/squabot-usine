// Moteur dessin animé maison de Squabot : les personnages cartoon de toon.ts (claude-shorts-skills, MIT), dessinés en
// 2D (Canvas, rapide sur processeur) sur nos décors (dessins ou vraies archives), pilotés par un fichier de scène que le
// bot écrit lui-même (scene.json, passé en props). Aucun code à écrire par vidéo.
import React, { useLayoutEffect, useRef } from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Pen, bodyFront, bodySide, Outfit, Expr, FrontOpts, SideOpts, Prop } from "../rail/toon";

export type Mot = { w: string; s: number; e: number };
export type Perso = {
  id: string; tenue: Outfit;
  /** trajet des pieds en fractions d'écran [[x, y], …] ; un seul point = immobile */
  chemin: [number, number][];
  /** temps (s, depuis le début du plan) du départ et de l'arrivée sur le chemin */
  de?: number; a?: number;
  /** hauteur du personnage en fraction de la hauteur d'écran (au premier point, puis au dernier) */
  taille?: number | [number, number];
  vue?: "face" | "profil"; mode?: "stand" | "stroll" | "march" | "sit";
  /** expressions dans le temps : [[t, "shock"], …] */
  expr?: [number, Expr][];
  parle?: boolean; accessoire?: Prop; bras?: FrontOpts["arm"];
  /** 0..1 : l'accessoire monte de la poitrine vers le visage (lire, boire) */
  hauteur_main?: number;
  apparait?: number; disparait?: number;
};
export type Objet = { image: string; x: number; y: number; l: number; apparait?: number; disparait?: number; rot?: number };
export type Plan = {
  debut: number; fin: number; fond: string;
  camera?: { zoom?: [number, number]; centre?: [number, number] };
  persos?: Perso[]; objets?: Objet[];
  /** fond en « cover » (défaut) ou « contain » sur flou */
  cadrage?: "cover" | "contain";
};
export type SceneProps = { plans: Plan[]; mots: Mot[]; duree: number };

const W = 1080, H = 1920;
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const ease = (t: number) => (t <= 0 ? 0 : t >= 1 ? 1 : t * t * (3 - 2 * t));

/** ouverture de la bouche (0..1) pendant la voix : une syllabe ≈ 0,17 s */
const parole = (mots: Mot[], t: number) => {
  for (const m of mots) if (t >= m.s && t < m.e) {
    const n = Math.max(1, Math.round((m.e - m.s) / 0.17));
    return Math.abs(Math.sin(Math.PI * ((t - m.s) / (m.e - m.s)) * n));
  }
  return 0;
};

const position = (p: Perso, t: number) => {
  const c = p.chemin, n = c.length;
  if (n === 1) return { x: c[0][0], y: c[0][1], k: 0, va: false, dx: 0 };
  const de = p.de ?? 0, a = p.a ?? de + 2, u = Math.max(0, Math.min(1, (t - de) / Math.max(0.01, a - de)));
  const seg = Math.min(n - 2, Math.floor(u * (n - 1))), lu = u * (n - 1) - seg;
  const A = c[seg], B = c[seg + 1];
  return { x: lerp(A[0], B[0], lu), y: lerp(A[1], B[1], lu), k: u, va: t >= de && t <= a, dx: B[0] - A[0] };
};

const exprA = (p: Perso, t: number): Expr => {
  let e: Expr = "neutral";
  for (const [tt, x] of p.expr ?? []) if (t >= tt) e = x;
  return e;
};

const Personnage: React.FC<{ p: Perso; t: number; mots: Mot[]; t0: number }> = ({ p, t, mots, t0 }) => {
  const ref = useRef<HTMLCanvasElement>(null);
  const pos = position(p, t);
  const tl = Array.isArray(p.taille) ? lerp(p.taille[0], p.taille[1], pos.k) : (p.taille ?? 0.42);
  const h = tl * H, w = h * 0.6;
  const marche = pos.va && p.mode !== "stand" && p.mode !== "sit";
  const vue = p.vue ?? (marche && Math.abs(pos.dx) > 0.05 ? "profil" : "face");
  const sens = pos.dx < 0 ? -1 : 1;
  const phase = marche ? (t * 1.9) % 1 : 0;           // ~2 pas par seconde
  const talk = p.parle ? parole(mots, t0 + t) : 0;
  const blink = (t * 1000) % 3700 < 120;
  const expr = exprA(p, t);
  useLayoutEffect(() => {
    const cv = ref.current; if (!cv) return;
    const g = cv.getContext("2d")!; g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, cv.width, cv.height);
    g.scale(cv.width / 600, cv.height / 1000);
    const pen = new Pen(g);
    if (vue === "profil") {
      const o: SideOpts = { phase, expr, mode: marche ? "march" : "stand", blink, seed: 3, prop: p.accessoire ?? undefined, stride: 0.8 };
      bodySide(pen, p.tenue, o);
    } else {
      const o: FrontOpts = { phase, expr, mode: marche ? "stroll" : (p.mode === "sit" ? "sit" : "stand"), blink, talk, seed: 3,
        prop: p.accessoire ?? null, arm: p.bras, reach: p.hauteur_main };
      bodyFront(pen, p.tenue, o);
    }
  });
  let op = 1;
  if (p.apparait !== undefined) op = Math.min(op, ease((t - p.apparait) / 0.25));
  if (p.disparait !== undefined) op = Math.min(op, 1 - ease((t - p.disparait) / 0.2));
  return (
    <div style={{ position: "absolute", left: pos.x * W - w / 2, top: pos.y * H - h * 0.975, width: w, height: h, opacity: op,
      transform: vue === "profil" && sens < 0 ? "scaleX(-1)" : undefined, zIndex: Math.round(pos.y * 1000) }}>
      <div style={{ position: "absolute", left: "18%", right: "18%", bottom: "0.5%", height: "4%", borderRadius: "50%",
        background: "rgba(20,10,25,.35)", filter: "blur(5px)" }} />
      <canvas ref={ref} width={Math.round(w)} height={Math.round(h)} style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }} />
    </div>
  );
};

const VuePlan: React.FC<{ plan: Plan; t: number; mots: Mot[] }> = ({ plan, t, mots }) => {
  const d = plan.fin - plan.debut, z = plan.camera?.zoom ?? [1, 1.06], c = plan.camera?.centre ?? [0.5, 0.55];
  const s = lerp(z[0], z[1], ease(t / Math.max(0.1, d)));
  const fond = staticFile(plan.fond);
  return (
    <AbsoluteFill style={{ overflow: "hidden", background: "#000" }}>
      <AbsoluteFill style={{ transform: `scale(${s})`, transformOrigin: `${c[0] * 100}% ${c[1] * 100}%` }}>
        {plan.cadrage === "contain" && <Img src={fond} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "cover", filter: "blur(30px) brightness(.5)" }} />}
        <Img src={fond} style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: plan.cadrage ?? "cover" }} />
        {(plan.objets ?? []).map((o, i) => {
          let op = 1;
          if (o.apparait !== undefined) op = Math.min(op, ease((t - o.apparait) / 0.25));
          if (o.disparait !== undefined) op = Math.min(op, 1 - ease((t - o.disparait) / 0.2));
          return <Img key={i} src={staticFile(o.image)} style={{ position: "absolute", left: (o.x - o.l / 2) * W, top: o.y * H, width: o.l * W,
            transform: `translateY(-50%) rotate(${o.rot ?? 0}deg)`, opacity: op, zIndex: 1, filter: "drop-shadow(0 8px 10px rgba(0,0,0,.45))" }} />;
        })}
        {(plan.persos ?? []).map((p) => <Personnage key={p.id} p={p} t={t} mots={mots} t0={plan.debut} />)}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const SceneSquabot: React.FC<SceneProps> = ({ plans, mots }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig(), t = f / fps;
  const plan = plans.find((p) => t >= p.debut && t < p.fin) ?? plans[plans.length - 1];
  if (!plan) return <AbsoluteFill style={{ background: "#000" }} />;
  return <VuePlan plan={plan} t={t - plan.debut} mots={mots} />;
};
