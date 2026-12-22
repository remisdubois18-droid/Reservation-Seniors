/* Service worker d'Activités Seniors : rend l'application installable et permet le pointage hors connexion.

   - Les fichiers de l'application (styles, scripts, icônes) et la page de pointage hors connexion sont gardés
     en cache à l'installation.
   - Pages : réseau d'abord ; sans réseau, la page de pointage hors connexion est montrée à la place.
   - Fichiers statiques : cache d'abord, mis à jour en arrière-plan.
   - La déconnexion vide ce cache : à chaque rafraîchissement des données du jour, la page demande donc de
     recharger la page hors connexion pour l'agent connecté, avec les fichiers qui manquent (message « garder-page »).
   - Aucune donnée personnelle n'est mise en cache ici : les séances du jour et les noms des inscrits sont gardés
     par la page (stockage local) ; à la déconnexion, la page les efface et vide ce cache. */
'use strict';

var CONFIG = /*__CONFIG__*/{};
var CACHE = 'seniors-' + (CONFIG.cache || 'dev');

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

// Numéro augmenté à chaque déconnexion (message « oublier ») : une remise en cache encore en route à ce moment-là
// est abandonnée, pour ne pas remettre sur l'appareil la page de l'agent qui vient de partir.
var generation = 0;

// Remet en cache les fichiers de l'application qui y manquent. « Quitter » vide ce cache et le navigateur peut ensuite
// servir styles et scripts depuis sa propre mémoire, sans passer par ici : sans ce complément, la page hors connexion
// s'ouvrirait sans son script (« Chargement des séances… » sans fin) et l'agent ne pourrait pas pointer.
// Au plus 5 secondes : un fichier qui ne répond pas (réseau faible) n'empêche pas de ranger la page.
function completerFichiers(cache) {
  var complement = Promise.all((CONFIG.fichiers || []).map(function (fichier) {
    return cache.match(fichier).then(function (present) { return present ? undefined : cache.add(fichier); });
  }));
  return Promise.race([complement, new Promise(function (resoudre) { setTimeout(resoudre, 5000); })]);
}

// Range la page hors connexion seulement si la réponse est correcte et non redirigée (une session terminée
// redirige vers la page de connexion, qui ne doit pas prendre sa place), et après les fichiers dont elle a besoin.
function rangerPage(reponse, numero) {
  if (!CONFIG.page || numero !== generation || !reponse.ok || reponse.redirected || reponse.type !== 'basic') {
    return Promise.resolve();
  }
  return caches.open(CACHE).then(function (cache) {
    return completerFichiers(cache).catch(function () { /* réseau faible : nouvel essai au prochain rafraîchissement */ })
      .then(function () { if (numero === generation) return cache.put(CONFIG.page, reponse); });
  });
}

self.addEventListener('message', function (event) {
  var demande = event.data || {};
  if (demande.type === 'oublier') {
    generation++;
    event.waitUntil(caches.keys().then(function (noms) {
      return Promise.all(noms.filter(function (n) { return n.indexOf('seniors-') === 0; })
        .map(function (n) { return caches.delete(n); }));
    }).catch(function () { /* rien */ }));
  } else if (demande.type === 'garder-page' && CONFIG.page) {
    var numero = generation;
    event.waitUntil(
      fetch(CONFIG.page, { credentials: 'same-origin', cache: 'no-store', headers: { 'X-Seniors-Automatique': '1' } })
        .then(function (reponse) { return rangerPage(reponse, numero); })
        .catch(function () { /* réseau faible : nouvel essai au prochain rafraîchissement */ })
    );
  }
});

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

  if (requete.mode === 'navigate' && CONFIG.page && url.pathname === CONFIG.page) {
    // Page hors connexion : réseau d'abord, mais pas plus de 5 secondes (réseau qui reste « en ligne » sans répondre).
    var reseau = fetch(requete).then(function (reponse) {
      rangerPage(reponse.clone(), generation).catch(function () { /* rien */ });
      return reponse;
    });
    var enCache = function () {
      return caches.open(CACHE).then(function (cache) { return cache.match(CONFIG.page); });
    };
    event.respondWith(new Promise(function (resoudre) {
      var fini = false;
      var servir = function (r) { if (!fini && r) { fini = true; resoudre(r); } };
      setTimeout(function () { enCache().then(servir); }, 5000);
      reseau.then(servir, function () {
        enCache().then(function (page) {
          servir(page || new Response('<h1>Hors connexion</h1>', { headers: { 'Content-Type': 'text/html' } }));
        });
      });
    }));
    return;
  }

  if (requete.mode === 'navigate') {
    event.respondWith(
      fetch(requete).then(function (reponse) {
        // Garde la dernière version de la page hors connexion (elle ne contient aucune donnée de participant).
        if (CONFIG.page && url.pathname === CONFIG.page) {
          rangerPage(reponse.clone(), generation).catch(function () { /* rien */ });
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
