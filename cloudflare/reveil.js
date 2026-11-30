// Réveil Squabot (Cloudflare Worker, gratuit) : toutes les 15 min, vérifie que le « cœur » de l'usine tourne sur GitHub
// et le relance s'il s'est arrêté. Les horaires de GitHub peuvent sauter des heures ; ceux de Cloudflare sont fiables.
const DEPOT = "https://api.github.com/repos/84dr55wgm2-eng/squabot-usine/actions/workflows/";
export default {
  async scheduled(event, env, ctx) {
    const h = { "Authorization": "Bearer " + env.REVEIL_TOKEN, "Accept": "application/vnd.github+json",
                "User-Agent": "squabot-reveil", "X-GitHub-Api-Version": "2022-11-28" };
    const r = await (await fetch(DEPOT + "coeur.yml/runs?per_page=1", { headers: h })).json();
    const st = r.workflow_runs && r.workflow_runs[0] && r.workflow_runs[0].status;
    if (st !== "in_progress" && st !== "queued" && st !== "waiting") {
      await fetch(DEPOT + "coeur.yml/dispatches", { method: "POST", headers: h, body: JSON.stringify({ ref: "main" }) });
      await fetch(DEPOT + "publier.yml/dispatches", { method: "POST", headers: h, body: JSON.stringify({ ref: "main" }) });
    }
  },
  async fetch() { return new Response("Squabot réveil : OK"); }
};
