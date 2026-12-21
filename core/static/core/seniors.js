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

  // Messages : disparaissent seuls, après 4,5 secondes pour un message court, le temps de le lire pour un long.
  function fondreMessages() {
    document.querySelectorAll('#toasts .toast').forEach(function (t) {
      var duree = Math.max(4500, t.textContent.trim().length * 60);
      setTimeout(function () { t.classList.add('fin'); setTimeout(function () { t.remove(); }, 450); }, duree);
    });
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
    oui.className = 'btn ' + (classe || 'btn-green');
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
    oeilsMotDePasse();
    codeDeSecours();
    fondreMessages();
    confirmations();
    filtres();
    blocsConditionnels();
    lieuxDuSite();
    impressions();
  });
})();
