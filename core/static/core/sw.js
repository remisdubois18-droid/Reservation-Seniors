/* Service worker d'Activités Seniors (complété au lot 8 : pointage hors connexion). */
'use strict';
self.addEventListener('install', function (e) { self.skipWaiting(); });
self.addEventListener('activate', function (e) { e.waitUntil(self.clients.claim()); });
