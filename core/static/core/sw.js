/* Service worker d'Activités Seniors : rend l'application installable et permet le pointage hors connexion.

   - Les fichiers de l'application (styles, scripts, icônes) et la page de pointage hors connexion sont gardés
     en cache à l'installation.
   - Pages : réseau d'abord ; sans réseau, la page de pointage hors connexion est montrée à la place.
   - Fichiers statiques : cache d'abord, mis à jour en arrière-plan.
   - Aucune donnée personnelle n'est mise en cache ici : les séances du jour et les noms des inscrits sont gardés
     par la page (stockage local), et tout est effacé à la déconnexion (en-tête Clear-Site-Data). */
'use strict';

var CONFIG = /*__CONFIG__*/{};
var CACHE = 'seniors-' + (CONFIG.version || 'dev');

self.addEventListener('install', function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) {
      var fichiers = (CONFIG.fichiers || []).slice();
      if (CONFIG.page) fichiers.push(CONFIG.page);
      return cache.addAll(fichiers).catch(function () { /* hors ligne pendant l'installation : réessai plus tard */ });
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener('activate', function (event) {
  event.waitUntil(
    caches.keys().then(function (noms) {
      return Promise.all(noms.filter(function (n) { return n.indexOf('seniors-') === 0 && n !== CACHE; })
        .map(function (n) { return caches.delete(n); }));
    }).then(function () { return self.clients.claim(); })
  );
});

function estStatique(url) { return url.pathname.indexOf('/static/') === 0; }

self.addEventListener('fetch', function (event) {
  var requete = event.request;
  if (requete.method !== 'GET') return;
  var url = new URL(requete.url);
  if (url.origin !== self.location.origin) return;

  if (estStatique(url)) {
    event.respondWith(
      caches.open(CACHE).then(function (cache) {
        return cache.match(requete).then(function (enCache) {
          var reseau = fetch(requete).then(function (reponse) {
            if (reponse.ok) cache.put(requete, reponse.clone());
            return reponse;
          }).catch(function () { return enCache; });
          return enCache || reseau;
        });
      })
    );
    return;
  }

  if (requete.mode === 'navigate') {
    event.respondWith(
      fetch(requete).then(function (reponse) {
        // Garde la dernière version de la page hors connexion (elle ne contient aucune donnée de participant).
        if (CONFIG.page && url.pathname === CONFIG.page && reponse.ok && !reponse.redirected) {
          var copie = reponse.clone();
          caches.open(CACHE).then(function (cache) { cache.put(CONFIG.page, copie); });
        }
        return reponse;
      }).catch(function () {
        return caches.open(CACHE).then(function (cache) { return cache.match(CONFIG.page); }).then(function (page) {
          return page || new Response('<h1>Hors connexion</h1>', { headers: { 'Content-Type': 'text/html' } });
        });
      })
    );
  }
});
