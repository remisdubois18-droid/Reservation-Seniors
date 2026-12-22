/* Écran laissé ouvert après la fin de la session (audit du 21 décembre 2026, DRO-12), avec Playwright et Chromium.

   Usage :
     SENIORS_URL=http://localhost:8000 \
     SENIORS_SESSION=<cookie « seniors_session » d'un agent connecté> \
     SENIORS_SEANCE=<uuid d'une séance du jour à pointer, facultatif> \
       node e2e/fin_de_session.js

   L'horloge de la page est avancée (page.clock) : aucune attente réelle.
   Vérifie, sur l'accueil et sur l'écran de pointage :
   - que la page reçoit la limite d'inactivité du serveur (data-limite) ;
   - qu'un geste sur l'écran repousse la fin ;
   - qu'au-delà de la limite sans geste, le contenu est masqué derrière « Session terminée » (noms absents de
     l'écran et du lecteur d'écran) ;
   - que l'avertissement réutilisable (SeniorsSession.avant) est appelé avant la fin ;
   - deux minutes avant la fermeture par le serveur, la fenêtre « Votre session va se fermer » (ACC-08) : temps
     restant relu sans prolonger, focus sur « Rester connecté », qui envoie une requête ordinaire ;
   - serveur qui ne répond pas : cette fenêtre peut être fermée pour finir ce qu'on fait ;
   - page de pointage hors connexion, sans réseau : l'agent qui touche l'écran n'est ni arrêté par cette fenêtre ni
     coupé à la fin du décompte du serveur ; sans geste, la page est masquée comme les autres. */
'use strict';

const { chromium } = require('playwright');

const BASE = process.env.SENIORS_URL || 'http://localhost:8000';

function verifier(condition, texte) {
  if (!condition) throw new Error(texte);
}

async function controler(contexte, adresse) {
  const page = await contexte.newPage();
  await page.clock.install();
  await page.goto(BASE + adresse);
  const limite = Number(await page.locator('body').getAttribute('data-limite'));
  verifier(limite > 0, `${adresse} : pas de limite d'inactivité sur la page`);
  await page.evaluate(() => {
    window.avertie = null;
    window.SeniorsSession.avant(120, (restant) => { window.avertie = restant; });
  });

  // Presque toute la limite, puis un geste : la fin est repoussée.
  await page.clock.runFor((limite - 30) * 1000);
  verifier(await page.locator('#session-terminee').count() === 0, `${adresse} : masquée trop tôt`);
  verifier(await page.evaluate(() => window.avertie) !== null, `${adresse} : avertissement non appelé`);
  await page.mouse.click(5, 5);
  await page.clock.runFor((limite - 30) * 1000);
  verifier(await page.locator('#session-terminee').count() === 0, `${adresse} : le geste n'a pas repoussé la fin`);
  verifier(await page.locator('#contenu').isVisible(), `${adresse} : contenu caché alors que la session continue`);

  // Plus aucun geste : au-delà de la limite, la page est masquée.
  await page.clock.runFor(60 * 1000);
  verifier(await page.locator('#session-terminee').isVisible(), `${adresse} : pas d'écran « Session terminée »`);
  verifier(!(await page.locator('#contenu').isVisible()), `${adresse} : le contenu reste visible`);
  verifier(await page.locator('#contenu').getAttribute('inert') !== null, `${adresse} : contenu encore accessible`);
  const lisible = await page.evaluate(() => document.body.innerText);
  verifier(lisible.includes('Session terminée') && !lisible.includes('Valider le pointage'),
    `${adresse} : texte encore lisible derrière l'écran`);
  verifier(await page.getByRole('button', { name: 'Se reconnecter' }).isVisible(), `${adresse} : pas de bouton`);
  await page.close();
  console.log(`${adresse} : correct (limite ${limite} s)`);
}

// Avertissement avant la fermeture par le serveur (ACC-08). Les réponses de l'adresse de maintien sont simulées :
// lecture automatique (sans prolonger) → 100 s restantes ; « Rester connecté » (requête ordinaire) → 3600 s.
async function controlerAvertissement(contexte, adresse) {
  const page = await contexte.newPage();
  await page.clock.install();
  const demandes = [];
  await page.route((url) => url.pathname === '/session/maintien/', (route) => {
    const automatique = route.request().headers()['x-seniors-automatique'] === '1';
    demandes.push(automatique ? 'automatique' : 'activite');
    return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ restant: automatique ? 100 : 3600 }) });
  });
  await page.goto(BASE + adresse);
  const restant = Number(await page.locator('body').getAttribute('data-restant'));
  verifier(restant > 120, `${adresse} : pas de temps restant donné par le serveur`);
  await page.clock.runFor((restant - 130) * 1000);
  verifier(await page.locator('#session-bientot-finie').count() === 0, `${adresse} : avertie trop tôt`);
  await page.clock.runFor(20 * 1000);
  const fenetre = page.getByRole('dialog', { name: 'Votre session va se fermer' });
  await fenetre.waitFor({ timeout: 5000 }).catch(() => { throw new Error(`${adresse} : pas de fenêtre d'avertissement`); });
  verifier(demandes[0] === 'automatique', `${adresse} : le temps restant devait d'abord être relu sans prolonger`);
  verifier(await page.evaluate(() => document.activeElement && document.activeElement.textContent === 'Rester connecté'),
    `${adresse} : focus absent du bouton « Rester connecté »`);
  await page.keyboard.press('Enter');
  await fenetre.waitFor({ state: 'detached', timeout: 5000 });
  verifier(demandes.includes('activite'), `${adresse} : « Rester connecté » n'a rien envoyé au serveur`);
  await page.clock.runFor(1000);
  verifier((await page.locator('#toasts').textContent()).includes('Vous restez connecté'), `${adresse} : pas de message`);
  verifier(await page.locator('#contenu').isVisible(), `${adresse} : contenu masqué alors que la session continue`);
  await page.close();
  console.log(`${adresse} : avertissement avant la fin correct`);
}

// Le serveur ne répond pas : la fenêtre d'avertissement n'empêche pas de finir.
async function controlerSansReponse(contexte, adresse) {
  const page = await contexte.newPage();
  await page.clock.install();
  await page.route((url) => url.pathname === '/session/maintien/', (route) => route.abort('failed'));
  await page.goto(BASE + adresse);
  const restant = Number(await page.locator('body').getAttribute('data-restant'));
  await page.clock.runFor((restant - 100) * 1000);
  const fenetre = page.getByRole('dialog', { name: 'Votre session va se fermer' });
  await fenetre.waitFor({ timeout: 5000 });
  await page.getByRole('button', { name: 'Rester connecté' }).click();
  await page.getByRole('button', { name: 'Continuer sans attendre' }).click();
  await page.clock.runFor(30 * 1000);
  verifier(await fenetre.count() === 0, `${adresse} : la fenêtre fermée est revenue`);
  verifier(await page.locator('#contenu').isVisible(), `${adresse} : contenu masqué avant la fin`);
  await page.close();
  console.log(`${adresse} : fenêtre fermée quand le serveur ne répond pas`);
}

async function controlerHorsConnexion(contexte) {
  const adresse = '/accueil/hors-connexion/';
  const page = await contexte.newPage();
  await page.clock.install();
  await page.goto(BASE + adresse);
  const restant = Number(await page.locator('body').getAttribute('data-restant'));
  const limite = Number(await page.locator('body').getAttribute('data-limite'));
  await contexte.setOffline(true);
  // Un geste toutes les cinq minutes, jusqu'après la fin du décompte du serveur.
  for (let passe = 0; passe < restant + 300; passe += 300) {
    await page.clock.runFor(300 * 1000);
    verifier(await page.locator('#session-bientot-finie').count() === 0, `${adresse} : fenêtre bloquante sans réseau`);
    verifier(await page.locator('#session-terminee').count() === 0, `${adresse} : agent actif coupé sans réseau`);
    await page.mouse.click(5, 5);
  }
  await page.clock.runFor((limite + 10) * 1000);
  verifier(await page.locator('#session-terminee').isVisible(), `${adresse} : page non masquée sans geste`);
  await contexte.setOffline(false);
  await page.close();
  console.log(`${adresse} : pointage sans réseau non bloqué, page masquée sans geste`);
}

(async () => {
  verifier(process.env.SENIORS_SESSION, 'SENIORS_SESSION manquant');
  const navigateur = await chromium.launch();
  const contexte = await navigateur.newContext({ viewport: { width: 1280, height: 800 }, serviceWorkers: 'block' });
  const { hostname } = new URL(BASE);
  await contexte.addCookies([{ name: 'seniors_session', value: process.env.SENIORS_SESSION, domain: hostname,
    path: '/' }]);
  try {
    await controler(contexte, '/accueil/');
    await controlerAvertissement(contexte, '/accueil/');
    await controlerSansReponse(contexte, '/accueil/');
    await controlerHorsConnexion(contexte);
    if (process.env.SENIORS_SEANCE) await controler(contexte, `/accueil/pointage/${process.env.SENIORS_SEANCE}/`);
  } finally {
    await navigateur.close();
  }
})().catch((erreur) => { console.error(erreur.message); process.exit(1); });
