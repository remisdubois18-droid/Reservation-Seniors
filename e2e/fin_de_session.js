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
   - que l'avertissement réutilisable (SeniorsSession.avant) est appelé avant la fin. */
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

(async () => {
  verifier(process.env.SENIORS_SESSION, 'SENIORS_SESSION manquant');
  const navigateur = await chromium.launch();
  const contexte = await navigateur.newContext({ viewport: { width: 1280, height: 800 }, serviceWorkers: 'block' });
  const { hostname } = new URL(BASE);
  await contexte.addCookies([{ name: 'seniors_session', value: process.env.SENIORS_SESSION, domain: hostname,
    path: '/' }]);
  try {
    await controler(contexte, '/accueil/');
    if (process.env.SENIORS_SEANCE) await controler(contexte, `/accueil/pointage/${process.env.SENIORS_SEANCE}/`);
  } finally {
    await navigateur.close();
  }
})().catch((erreur) => { console.error(erreur.message); process.exit(1); });
