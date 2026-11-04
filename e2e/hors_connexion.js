/* Test de bout en bout du pointage hors connexion (lot 8), avec Playwright et Chromium.

   Usage :
     SENIORS_URL=http://localhost:8000 SENIORS_SESSION=<cookie « seniors_session » d'un agent connecté> \
       node e2e/hors_connexion.js
   Prérequis : une séance du jour, déjà commencée, non pointée, avec des inscrits (docs/developpement.md).

   Déroulé : l'accueil est ouvert en ligne (le service worker s'installe, les séances du jour sont gardées), le
   réseau est coupé, la page hors connexion est servie par le service worker, un pointage est validé (bandeau
   « Hors connexion — 1 pointage en attente d'envoi »), puis le réseau revient et l'envoi part tout seul. */
'use strict';

const { chromium } = require('playwright');

const BASE = process.env.SENIORS_URL || 'http://localhost:8000';
const SORTIE = process.env.SORTIE || '.';

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const hote = new URL(BASE).hostname;
  await ctx.addCookies([{ name: 'seniors_session', value: process.env.SENIORS_SESSION, domain: hote, path: '/' }]);
  const page = await ctx.newPage();
  const erreurs = [];
  page.on('pageerror', (e) => erreurs.push(e.message));

  await page.goto(BASE + '/accueil/');
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.waitForFunction(() => localStorage.getItem('seniors.hc.donnees') !== null, null, { timeout: 10000 });
  await page.reload();
  await page.goto(BASE + '/accueil/hors-connexion/');

  await ctx.setOffline(true);
  await page.goto(BASE + '/accueil/hors-connexion/');
  await page.waitForSelector('#hors-connexion .lrow');
  await page.locator('#hors-connexion button', { hasText: 'Faire le pointage' }).first().click();
  await page.locator('.pt-btn.a').first().click();
  await page.locator('#hors-connexion button', { hasText: 'Valider le pointage' }).click();
  await page.locator('#confirmation-oui').click();
  await page.waitForTimeout(500);
  const bandeau = await page.locator('#bandeau-hors-connexion-texte').textContent();
  await page.screenshot({ path: SORTIE + '/hors-connexion-attente.png' });

  await ctx.setOffline(false);
  await page.waitForFunction(() => JSON.parse(localStorage.getItem('seniors.hc.envois') || '[]').length === 0,
    null, { timeout: 15000 });
  const cache = await page.locator('#bandeau-hors-connexion').isHidden();
  await browser.close();

  const ok = bandeau.startsWith('Hors connexion — 1 pointage') && cache && erreurs.length === 0;
  console.log(ok ? 'OK : pointage gardé hors connexion puis envoyé au retour du réseau.' : 'ÉCHEC', bandeau, erreurs);
  process.exit(ok ? 0 : 1);
})();
