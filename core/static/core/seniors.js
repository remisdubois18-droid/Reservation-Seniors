/* Activités Seniors — comportements communs (sans bibliothèque, sans compilation).
   Tout fonctionne aussi sans JavaScript : ces scripts ne font qu'améliorer le confort. */
'use strict';

(function () {
  // Hors session (page de connexion, session expirée) : les noms des inscrits gardés pour le mode hors connexion
  // n'ont plus rien à faire sur l'appareil. La file des pointages non envoyés est gardée : elle partira dès que
  // l'agent se reconnecte.
  if (document.body && !document.body.dataset.agent) {
    try { localStorage.removeItem('seniors.hc.donnees'); localStorage.removeItem('seniors.hc.rafraichi'); }
    catch (e) { /* rien */ }
  }

  // Messages (« Fiche enregistrée. », erreurs…) : la zone est vidée au chargement puis les messages y sont remis
  // après un court délai, pour que les lecteurs d'écran les annoncent (une zone déjà remplie au chargement n'est pas
  // lue). Les erreurs et les avertissements restent jusqu'à ce qu'on les ferme ; les autres disparaissent après le
  // temps de les lire, sauf tant que le pointeur ou le focus est dessus. Chacun a un bouton « Fermer ».
  // Sans JavaScript, les messages restent affichés tels que le serveur les a écrits.
  // Script commun : window.SeniorsMessage(texte, genre) (genre : success, info, warning ou error).
  var GENRES = ['error', 'warning', 'success', 'info'];
  var DELAI_ANNONCE = 400;
  var chargee = null;
  function fermerMessage(t) {
    if (t.classList.contains('fin')) return;
    t.classList.add('fin');
    setTimeout(function () { t.remove(); }, 450);
  }
  function placerMessage(t, genre) {
    var zone = document.getElementById('toasts');
    if (!zone) return;
    var persistant = genre === 'error' || genre === 'warning';
    // Erreur : annoncée tout de suite ; autre message : lu à la suite de ce que dit le lecteur d'écran.
    if (persistant) t.setAttribute('role', 'alert'); else t.removeAttribute('role');
    var fermer = document.createElement('button');
    fermer.type = 'button';
    fermer.className = 'toast-fermer';
    fermer.textContent = 'Fermer';
    fermer.addEventListener('click', function () { fermerMessage(t); });
    t.appendChild(fermer);
    zone.appendChild(t);
    if (persistant) return;
    var duree = Math.max(8000, t.textContent.trim().length * 80);
    var survol = false;
    t.addEventListener('pointerenter', function () { survol = true; });
    t.addEventListener('pointerleave', function () { survol = false; });
    (function attendre(ms) {
      setTimeout(function () {
        if (survol || t.contains(document.activeElement)) { attendre(1000); return; }
        fermerMessage(t);
      }, ms);
    })(duree);
  }
  function SeniorsMessage(texte, genre) {
    var t = document.createElement('div');
    t.className = 'toast ' + (GENRES.indexOf(genre) >= 0 ? genre : 'success');
    var span = document.createElement('span');
    span.textContent = texte;
    t.appendChild(span);
    // Juste après le chargement, un message est remis un peu plus tard, pour être annoncé.
    var attente = chargee === null ? DELAI_ANNONCE : Math.max(0, chargee + DELAI_ANNONCE - Date.now());
    setTimeout(function () { placerMessage(t, GENRES.indexOf(genre) >= 0 ? genre : 'success'); }, attente);
  }
  window.SeniorsMessage = SeniorsMessage;
  function messagesDuServeur() {
    var zone = document.getElementById('toasts');
    if (!zone) return;
    var recus = Array.prototype.slice.call(zone.querySelectorAll('.toast'));
    recus.forEach(function (t) { t.remove(); });
    if (!recus.length) return;
    setTimeout(function () {
      recus.forEach(function (t) {
        var genre = GENRES.filter(function (g) { return t.classList.contains(g); })[0] || 'info';
        placerMessage(t, genre);
      });
    }, DELAI_ANNONCE);
  }

  // Fenêtre de confirmation commune : window.SeniorsConfirmer(titre, texte, bouton, classe, siOui).
  // Les formulaires <form data-confirmer="Question ?" data-confirmer-texte="…" data-confirmer-bouton="Oui, …">
  // l'utilisent automatiquement. Sans JavaScript, ils sont envoyés sans cette étape.
  var siOui = null;
  function confirmer(titre, texte, bouton, classe, rappel) {
    var dialog = document.getElementById('confirmation');
    if (!dialog || typeof dialog.showModal !== 'function') { rappel(); return; }
    document.getElementById('confirmation-titre').textContent = titre;
    document.getElementById('confirmation-texte').textContent = texte || '';
    var oui = document.getElementById('confirmation-oui');
    oui.querySelector('span').textContent = bouton || 'Oui, confirmer';
    oui.className = 'btn ' + (classe || 'btn-primary');
    siOui = rappel;
    dialog.showModal();
  }
  window.SeniorsConfirmer = confirmer;

  function confirmations() {
    var dialog = document.getElementById('confirmation');
    if (!dialog) return;
    document.getElementById('confirmation-oui').addEventListener('click', function () {
      dialog.close();
      var rappel = siOui; siOui = null;
      if (rappel) rappel();
    });
    dialog.querySelectorAll('[data-fermer]').forEach(function (b) {
      b.addEventListener('click', function () { dialog.close(); siOui = null; });
    });
    document.addEventListener('submit', function (e) {
      var form = e.target;
      if (!form.dataset || !form.dataset.confirmer || form.dataset.confirme === '1') return;
      e.preventDefault();
      var bouton = e.submitter || null;
      confirmer(form.dataset.confirmer, form.dataset.confirmerTexte, form.dataset.confirmerBouton,
        form.dataset.confirmerClasse, function () {
          form.dataset.confirme = '1';
          if (bouton && bouton.name) {
            var champ = document.createElement('input');
            champ.type = 'hidden'; champ.name = bouton.name; champ.value = bouton.value;
            form.appendChild(champ);
          }
          form.submit();
        });
    });
  }

  // Filtre instantané d'une liste : <input data-filtre="#liste"> ; éléments filtrés : [data-nom].
  function filtres() {
    document.querySelectorAll('input[data-filtre]').forEach(function (champ) {
      var liste = document.querySelector(champ.dataset.filtre);
      if (!liste) return;
      var vide = document.querySelector(champ.dataset.filtreVide || '#rien');
      var normaliser = function (s) {
        return (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
      };
      var appliquer = function () {
        var q = normaliser(champ.value);
        var n = 0;
        liste.querySelectorAll('[data-nom]').forEach(function (el) {
          var ok = !q || normaliser(el.dataset.nom).indexOf(q) !== -1;
          el.hidden = !ok;
          if (ok) n++;
        });
        if (vide) vide.hidden = n !== 0;
      };
      champ.addEventListener('input', appliquer);
      appliquer();
    });
  }

  // Lieux d'une activité : seuls ceux du site choisi s'affichent. Le bloc des lieux porte data-lieux-du-site="<nom
  // des boutons du site>" et chaque lieu data-sites="<identifiants des sites>". Sans JavaScript, tous les lieux
  // restent affichés et le serveur vérifie.
  function lieuxDuSite() {
    document.querySelectorAll('[data-lieux-du-site]').forEach(function (bloc) {
      var form = bloc.closest('form');
      var nom = bloc.dataset.lieuxDuSite;
      if (!form) return;
      function appliquer(changement) {
        var site = form.querySelector('input[name="' + nom + '"]:checked');
        bloc.querySelectorAll('input[data-sites]').forEach(function (input) {
          // Au chargement, le lieu déjà choisi reste visible et coché (même s'il n'est plus du site).
          var visible = !site || input.dataset.sites.split(' ').indexOf(site.value) >= 0 || (!changement && input.checked);
          input.closest('label').hidden = !visible;
          if (!visible && input.checked) {
            input.checked = false;
            var aucun = bloc.querySelector('input[value=""]');
            if (aucun) aucun.checked = true;
          }
        });
      }
      form.querySelectorAll('input[name="' + nom + '"]').forEach(function (r) {
        r.addEventListener('change', function () { appliquer(true); });
      });
      appliquer(false);
    });
  }

  // Blocs affichés selon un choix : <div data-montrer-si="moment=avant,apres"> n'apparaît que si le bouton « moment »
  // coché vaut « avant » ou « après ». Sans JavaScript, tout reste affiché et le serveur ignore ce qui ne sert pas.
  function blocsConditionnels() {
    document.querySelectorAll('[data-montrer-si]').forEach(function (bloc) {
      var form = bloc.closest('form');
      var regle = bloc.dataset.montrerSi.split('=');
      if (!form || regle.length !== 2) return;
      var valeurs = regle[1].split(',');
      function appliquer() {
        var coche = form.querySelector('input[name="' + regle[0] + '"]:checked');
        bloc.hidden = !coche || valeurs.indexOf(coche.value) < 0;
      }
      form.querySelectorAll('input[name="' + regle[0] + '"]').forEach(function (r) {
        r.addEventListener('change', appliquer);
      });
      appliquer();
    });
  }

  // Résumé des erreurs d'un formulaire (core/_erreurs_form.html) : il reçoit le focus au chargement, pour être lu
  // en premier ; chacun de ses liens met le focus sur le champ concerné.
  function resumeErreurs() {
    var resume = document.querySelector('.resume-erreurs');
    if (!resume) return;
    resume.setAttribute('tabindex', '-1');
    try { resume.focus(); } catch (e) { /* rien */ }
    resume.querySelectorAll('a[href^="#"]').forEach(function (lien) {
      lien.addEventListener('click', function (e) {
        var champ = document.getElementById(lien.getAttribute('href').slice(1));
        if (!champ) return;
        e.preventDefault();
        champ.focus();
      });
    });
  }

  // Boutons « Imprimer »
  function impressions() {
    document.querySelectorAll('[data-imprimer]').forEach(function (b) {
      b.addEventListener('click', function () { window.print(); });
    });
  }

  // Champs de mot de passe : bouton « œil » pour voir ce qu'on tape (ajouté seulement si JavaScript marche).
  function oeilsMotDePasse() {
    document.querySelectorAll('input[type=password]').forEach(function (champ) {
      var boite = document.createElement('div');
      boite.className = 'champ-mdp';
      champ.parentNode.insertBefore(boite, champ);
      boite.appendChild(champ);
      var bouton = document.createElement('button');
      bouton.type = 'button';
      bouton.className = 'oeil';
      bouton.setAttribute('aria-pressed', 'false');
      bouton.setAttribute('aria-label', 'Afficher le mot de passe');
      bouton.textContent = 'Afficher';
      bouton.addEventListener('click', function () {
        var visible = champ.type === 'password';
        champ.type = visible ? 'text' : 'password';
        bouton.setAttribute('aria-pressed', visible ? 'true' : 'false');
        bouton.setAttribute('aria-label', visible ? 'Masquer le mot de passe' : 'Afficher le mot de passe');
        bouton.textContent = visible ? 'Masquer' : 'Afficher';
      });
      boite.appendChild(bouton);
    });
  }

  // Page du code de sécurité : pavé numérique par défaut, clavier complet sur demande (code de secours).
  function codeDeSecours() {
    document.querySelectorAll('[data-code-secours]').forEach(function (lien) {
      var champ = document.getElementById(lien.getAttribute('aria-controls'));
      if (!champ) return;
      lien.hidden = false;
      lien.addEventListener('click', function (e) {
        e.preventDefault();
        champ.setAttribute('inputmode', 'text');
        champ.focus();
        lien.hidden = true;
      });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    chargee = Date.now();
    oeilsMotDePasse();
    codeDeSecours();
    messagesDuServeur();
    confirmations();
    filtres();
    blocsConditionnels();
    lieuxDuSite();
    impressions();
    resumeErreurs();
  });
})();
