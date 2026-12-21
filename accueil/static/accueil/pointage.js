/* Écran de pointage (7.2) : compteurs, ordre et affichage des noms (mémorisés sur l'appareil),
   conservation des choix pendant « Ajouter une personne », confirmation récapitulant les absents.
   Le pointage validé part par fetch avec un délai d'attente : si le réseau ne répond pas (même « en ligne »),
   il est gardé sur la tablette et envoyé plus tard (hors-connexion.js). Les choix en cours ne sont effacés
   qu'après une réponse du serveur.
   Sans JavaScript, le formulaire fonctionne aussi (page de confirmation côté serveur). */
'use strict';

(function () {
  var CLE_ORDRE = 'seniors.pointage.ordre';        // « inscription » ou « alpha »
  var CLE_AFFICHAGE = 'seniors.pointage.affichage'; // « prenom » (Prénom Nom) ou « nom » (Nom Prénom)
  var DELAI_ENVOI = 15000;                          // au-delà, le réseau est jugé trop faible (millisecondes)

  function lire(cle, defaut) { try { return localStorage.getItem(cle) || defaut; } catch (e) { return defaut; } }
  function ecrire(cle, valeur) { try { localStorage.setItem(cle, valeur); } catch (e) { /* stockage indisponible */ } }

  document.addEventListener('DOMContentLoaded', function () {
    var form = document.getElementById('form-pointage');
    if (!form) return;
    var liste = document.getElementById('liste-pointage');
    var lignes = Array.prototype.slice.call(liste.querySelectorAll('.pt-row'));
    var cleEtat = 'seniors.pointage.encours.' + form.dataset.seance;
    // Aperçu « Voir comme » : les choix ne sont ni repris ni gardés (rien ne reste dans l'onglet après l'aperçu).
    var apercu = document.body.hasAttribute('data-apercu');

    function pluriel(n, s, p) { return n <= 1 ? s : p; }

    function compter() {
      var p = 0, a = 0;
      lignes.forEach(function (l) {
        var abs = l.querySelector('input[value="absent"]');
        if (abs && abs.checked) a++; else p++;
      });
      document.getElementById('nb-presents').textContent = p;
      document.getElementById('nb-absents').textContent = a;
      document.getElementById('lib-presents').textContent = pluriel(p, 'présent', 'présents');
      document.getElementById('lib-absents').textContent = pluriel(a, 'absent', 'absents');
      return { presents: p, absents: a };
    }

    function etatCourant() {
      var etat = {};
      form.querySelectorAll('input[type="radio"]:checked').forEach(function (r) { etat[r.name] = r.value; });
      return etat;
    }

    // Choix en cours gardés le temps d'aller ajouter une personne (onglet seulement, effacés après validation).
    try {
      var sauve = apercu ? null : JSON.parse(sessionStorage.getItem(cleEtat) || 'null');
      if (sauve) {
        Object.keys(sauve).forEach(function (nom) {
          var r = form.querySelector('input[name="' + nom + '"][value="' + sauve[nom] + '"]');
          if (r) r.checked = true;
        });
      }
    } catch (e) { /* rien */ }

    form.addEventListener('change', function () {
      compter();
      if (apercu) return;
      try { sessionStorage.setItem(cleEtat, JSON.stringify(etatCourant())); } catch (e) { /* rien */ }
    });

    // Ordre (inscription / alphabétique) et affichage (« Prénom Nom » / « Nom Prénom »).
    var choixOrdre = document.getElementById('choix-ordre');
    var choixAffichage = document.getElementById('choix-affichage');
    function marquer(groupe, valeur) {
      Array.prototype.forEach.call(groupe.querySelectorAll('.seg-btn'), function (b) {
        b.setAttribute('aria-pressed', b.dataset.valeur === valeur ? 'true' : 'false');
      });
    }
    function brancher(groupe, cle, defaut) {
      groupe.addEventListener('click', function (e) {
        var b = e.target.closest ? e.target.closest('.seg-btn') : null;
        if (!b) return;
        ecrire(cle, b.dataset.valeur); appliquer();
      });
    }
    function comparerNoms(a, b) {
      var cle = function (l) { return (l.dataset.nom + ' ' + l.dataset.prenom).toLocaleLowerCase('fr'); };
      return cle(a).localeCompare(cle(b), 'fr');
    }
    function appliquer() {
      var ordre = lire(CLE_ORDRE, 'inscription');
      var affichage = lire(CLE_AFFICHAGE, 'prenom');
      var triees = lignes.slice().sort(ordre === 'alpha' ? comparerNoms : function (a, b) {
        return Number(a.dataset.ordre) - Number(b.dataset.ordre);
      });
      triees.forEach(function (l) {
        liste.appendChild(l);
        l.querySelector('.js-nom').textContent = affichage === 'nom'
          ? l.dataset.nom + ' ' + l.dataset.prenom : l.dataset.prenom + ' ' + l.dataset.nom;
      });
      marquer(choixOrdre, ordre);
      marquer(choixAffichage, affichage);
    }
    if (lignes.length) {
      choixOrdre.hidden = false;
      choixAffichage.hidden = false;
      brancher(choixOrdre, CLE_ORDRE);
      brancher(choixAffichage, CLE_AFFICHAGE);
      appliquer();
    }
    compter();

    function oublierChoix() { try { sessionStorage.removeItem(cleEtat); } catch (err) { /* rien */ } }

    // Bouton « Valider » grisé pendant l'envoi (et remis en état si la page revient par « Précédent »).
    var boutonValider = form.querySelector('button[type="submit"]');
    var texteBouton = boutonValider && boutonValider.lastChild && boutonValider.lastChild.nodeType === 3
      ? boutonValider.lastChild : null;
    var libelleBouton = texteBouton ? texteBouton.nodeValue : '';
    function patienter(oui) {
      form.dataset.envoi = oui ? '1' : '';
      if (!boutonValider) return;
      boutonValider.disabled = oui;
      if (texteBouton) texteBouton.nodeValue = oui ? 'Envoi en cours…' : libelleBouton;
    }
    window.addEventListener('pageshow', function (e) {
      if (e.persisted) {
        patienter(false); form.dataset.confirme = '';
        form.querySelectorAll('input[type="radio"]').forEach(function (r) { r.disabled = false; });
      }
    });

    // Messages de la page reçue (« Pointage enregistré. », erreur…). fetch a suivi la redirection : le serveur
    // les a déjà donnés une fois, ils sont donc recopiés pour s'afficher sur la page suivante.
    function genreDe(toast) {
      return ['error', 'warning', 'success', 'info'].filter(function (g) { return toast.classList.contains(g); })[0]
        || 'info';
    }

    // En ligne : envoi par fetch avec un délai d'attente. Un réseau faible peut rester « en ligne » sans répondre ;
    // dans ce cas, le pointage est gardé sur la tablette comme hors connexion. Un double envoi est sans danger :
    // le serveur reconnaît un pointage déjà enregistré à l'identique.
    function envoyerEnLigne(hc) {
      // Ce qui part est figé : les choix ne changent plus pendant l'envoi (la file recevrait sinon autre chose).
      var etat = etatCourant();
      var donnees = new FormData(form);
      patienter(true);
      form.querySelectorAll('input[type="radio"]').forEach(function (r) { r.disabled = true; });
      var controle = new AbortController();
      var minuterie = setTimeout(function () { controle.abort(); }, DELAI_ENVOI);
      var reponse = null;
      fetch(form.action, {
        method: 'POST', body: donnees, credentials: 'same-origin', redirect: 'follow',
        // Session terminée : les intergiciels répondent 401 au lieu de rediriger (l'avis de déconnexion reste dû).
        headers: { 'Accept': 'application/json, text/html;q=0.9' }, signal: controle.signal
      })
        .then(function (r) {
          reponse = r;
          return r.text().catch(function () { return ''; });
        })
        .then(function (html) {
          clearTimeout(minuterie);
          apresReponse(hc, reponse, html);
        }, function () {
          clearTimeout(minuterie);
          hc.enregistrerPointage(form, etat, 'Le réseau ne répond pas : le pointage est gardé sur la ' +
            'tablette. Il partira tout seul dès que la connexion le permettra.', 'warning');
        });
    }

    function apresReponse(hc, r, html) {
      if (r.status === 401) {
        hc.annoncer('Le pointage n’a pas été enregistré (session terminée).', 'error');
        window.location.assign(window.location.pathname + window.location.search);
        return;
      }
      var page = null;
      try { page = new DOMParser().parseFromString(html || '', 'text/html'); } catch (err) { /* rien */ }
      var adresse = new URL(r.url, window.location.href);
      if (!r.redirected && r.ok && adresse.pathname === window.location.pathname && page &&
          page.querySelector('input[name="ecart_vu"]')) {
        // Validé entre-temps sur un autre appareil : rien n'est enregistré ; l'envoi classique du même
        // formulaire affiche l'écran qui liste les différences et laisse l'agent choisir.
        form.querySelectorAll('input[type="radio"]').forEach(function (b) { b.disabled = false; });
        form.submit();
        return;
      }
      if (r.redirected && adresse.pathname === window.location.pathname) {
        // Retour sur l'écran de pointage : le serveur a traité le pointage (enregistré, ou refusé avec un message).
        oublierChoix();
        if (page) {
          page.querySelectorAll('#toasts .toast').forEach(function (t) {
            hc.annoncer(t.textContent.trim(), genreDe(t));
          });
        }
      } else {
        // Page d'erreur (code 200 ou non), séance fermée, session terminée… : rien n'est enregistré. Les choix
        // restent gardés : l'écran de pointage les remettra si l'agent y revient.
        var titre = adresse.pathname === window.location.pathname && page && page.querySelector('main h1');
        hc.annoncer('Le pointage n’a pas été enregistré (' +
          (titre ? titre.textContent.trim() : 'session terminée') + ').', 'error');
      }
      window.location.href = r.url;
    }

    // Confirmation récapitulant les absents.
    form.addEventListener('submit', function (e) {
      if (form.dataset.envoi === '1') { e.preventDefault(); return; }
      if (form.dataset.confirme === '1') return;
      e.preventDefault();
      var c = compter();
      var absents = lignes.filter(function (l) {
        var abs = l.querySelector('input[value="absent"]'); return abs && abs.checked;
      }).map(function (l) { return l.querySelector('.js-nom').textContent; });
      var texte = c.presents + ' ' + pluriel(c.presents, 'présent', 'présents') + ', ' + c.absents + ' ' +
        pluriel(c.absents, 'absent', 'absents') + '.';
      if (absents.length) texte += ' ' + pluriel(absents.length, 'Absent', 'Absents') + ' : ' + absents.join(', ') + '.';
      var envoyer = function () {
        var hc = window.SeniorsHorsConnexion;
        // Déjà hors ligne : le pointage va directement dans la file de la tablette. Les choix en cours restent
        // gardés jusqu'à la réponse du serveur (hors-connexion.js les efface à l'envoi).
        if (hc && !navigator.onLine) {
          hc.enregistrerPointage(form, etatCourant());
          return;
        }
        var champ = document.createElement('input');
        champ.type = 'hidden'; champ.name = 'confirme'; champ.value = '1';
        form.appendChild(champ);
        form.dataset.confirme = '1';
        if (!hc || !window.fetch || !window.AbortController || !window.FormData || !window.DOMParser) {
          oublierChoix();
          form.submit();
          return;
        }
        envoyerEnLigne(hc);
      };
      window.SeniorsConfirmer(
        form.dataset.correction === '1' ? 'Enregistrer la correction ?' : 'Valider le pointage ?',
        texte, 'Oui, valider', 'btn-primary', envoyer);
    });
  });
})();
