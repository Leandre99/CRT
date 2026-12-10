/*
  Horloge du bot CRT sur Cloudflare Workers (gratuit, sans carte, PC éteint).

  Deriv refuse les connexions venant des serveurs de Cloudflare, et GitHub lance ses passages programmés de façon
  irrégulière. Ce worker sert donc seulement d'horloge fiable : toutes les 5 minutes (à :01 :06 :11 … juste après
  la clôture des bougies M15 et H1), il demande à GitHub un passage du bot (workflow « signaux »). C'est GitHub qui
  analyse le marché, lit tes commandes Telegram et passe les ordres sur le compte démo.

  Secrets (Cloudflare > Settings > Variables and Secrets) :
    GITHUB_TOKEN     = jeton GitHub « fine-grained », droit Actions en lecture et écriture sur le dépôt CRT
    TELEGRAM_TOKEN   = jeton du bot Telegram du CRT (pour le message d'essai seulement)
    TELEGRAM_CHAT_ID = identifiant de ta discussion avec ce bot
  Déclencheur (wrangler.jsonc, ou Settings > Triggers > Cron Triggers) : 1-59/5 * * * *
  Essai : https://<ton-worker>.workers.dev/test?cle=<TELEGRAM_CHAT_ID>
*/

const WORKFLOW = "https://api.github.com/repos/Leandre99/CRT/actions/workflows/signaux.yml/dispatches";

export async function reveiller(env, fetchFn = fetch) {
  if (!env.GITHUB_TOKEN) throw new Error("secret GITHUB_TOKEN manquant");
  const r = await fetchFn(WORKFLOW, {
    method: "POST",
    headers: { Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "crt-horloge", "Content-Type": "application/json" },
    body: JSON.stringify({ ref: "main" }) });
  if (r.status !== 204) throw new Error(`GitHub a refusé le lancement (${r.status}) ${(await r.text()).slice(0, 200)}`);
  console.log("passage GitHub demandé");
}

async function telegram(env, text, fetchFn = fetch) {
  const r = await fetchFn(`https://api.telegram.org/bot${env.TELEGRAM_TOKEN}/sendMessage`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text }) });
  if (!r.ok) throw new Error(`Telegram a refusé le message (${r.status})`);
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(reveiller(env));
  },
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/test") {
      if (!env.TELEGRAM_CHAT_ID || url.searchParams.get("cle") !== String(env.TELEGRAM_CHAT_ID))
        return new Response("clé absente ou incorrecte", { status: 403 });
      try {
        await reveiller(env);
        await telegram(env, "🔔 Horloge CRT branchée : GitHub sera réveillé toutes les 5 minutes.");
        return new Response("OK : passage GitHub demandé et message d'essai envoyé sur Telegram.");
      } catch (e) {
        return new Response("ÉCHEC : " + e.message, { status: 500 });
      }
    }
    return new Response("Horloge du bot CRT : réveil de GitHub toutes les 5 minutes.");
  },
};
