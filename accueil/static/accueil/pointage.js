/* Écran de pointage (7.2) : compteurs, ordre et affichage des noms (mémorisés sur l'appareil),
   conservation des choix pendant « Ajouter une personne », confirmation récapitulant les absents.
   Sans JavaScript, le formulaire fonctionne aussi (page de confirmation côté serveur). */
'use strict';

(function () {
  var CLE_ORDRE = 'seniors.pointage.ordre';        // « inscription » ou « alpha »
  var CLE_AFFICHAGE = 'seniors.pointage.affichage'; // « prenom » (Prénom Nom) ou « nom » (Nom Prénom)

  function lire(cle, defaut) { try { return localStorage.getItem(cle) || defaut; } catch (e) { return defaut; } }
  function ecrire(cle, valeur) { try { localStorage.setItem(cle, valeur); } catch (e) { /* stockage indisponible */ } }

  document.addEventListener('DOMContentLoaded', function () {
    var form = document.getElementById('form-pointage');
    if (!form) return;
    var liste = document.getElementById('liste-pointage');
    var lignes = Array.prototype.slice.call(liste.querySelectorAll('.pt-row'));
    var cleEtat = 'seniors.pointage.encours.' + form.dataset.seance;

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
      var sauve = JSON.parse(sessionStorage.getItem(cleEtat) || 'null');
      if (sauve) {
        Object.keys(sauve).forEach(function (nom) {
          var r = form.querySelector('input[name="' + nom + '"][value="' + sauve[nom] + '"]');
          if (r) r.checked = true;
        });
      }
    } catch (e) { /* rien */ }

    form.addEventListener('change', function () {
      compter();
      try { sessionStorage.setItem(cleEtat, JSON.stringify(etatCourant())); } catch (e) { /* rien */ }
    });

    // Ordre (inscription / alphabétique) et affichage (« Prénom Nom » / « Nom Prénom »).
    var boutonOrdre = document.getElementById('bouton-ordre');
    var boutonAffichage = document.getElementById('bouton-affichage');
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
      boutonOrdre.querySelector('span').textContent = ordre === 'alpha' ? 'Ordre d’inscription' : 'Ordre alphabétique';
      boutonAffichage.querySelector('span').textContent = affichage === 'nom' ? 'Afficher « Prénom Nom »' : 'Afficher « Nom Prénom »';
    }
    if (lignes.length) {
      boutonOrdre.hidden = false;
      boutonAffichage.hidden = false;
      boutonOrdre.addEventListener('click', function () {
        ecrire(CLE_ORDRE, lire(CLE_ORDRE, 'inscription') === 'alpha' ? 'inscription' : 'alpha'); appliquer();
      });
      boutonAffichage.addEventListener('click', function () {
        ecrire(CLE_AFFICHAGE, lire(CLE_AFFICHAGE, 'prenom') === 'nom' ? 'prenom' : 'nom'); appliquer();
      });
      appliquer();
    }
    compter();

    // Confirmation récapitulant les absents.
    form.addEventListener('submit', function (e) {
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
        try { sessionStorage.removeItem(cleEtat); } catch (err) { /* rien */ }
        if (window.SeniorsHorsConnexion && !navigator.onLine) {
          window.SeniorsHorsConnexion.enregistrerPointage(form, etatCourant());
          return;
        }
        var champ = document.createElement('input');
        champ.type = 'hidden'; champ.name = 'confirme'; champ.value = '1';
        form.appendChild(champ);
        form.dataset.confirme = '1';
        form.submit();
      };
      window.SeniorsConfirmer(
        form.dataset.correction === '1' ? 'Enregistrer la correction ?' : 'Valider le pointage ?',
        texte, 'Oui, valider', 'btn-green', envoyer);
    });
  });
})();
