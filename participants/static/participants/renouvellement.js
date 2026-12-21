/* Renouvellement : « Cocher tout le monde sur cette page » (sans JavaScript, les cases se cochent une à une). */
'use strict';

(function () {
  document.addEventListener('DOMContentLoaded', function () {
    var bouton = document.getElementById('cocher-page');
    var liste = document.getElementById('liste-renouvellement');
    if (!bouton || !liste) return;
    var cases = Array.prototype.slice.call(liste.querySelectorAll('input.case:not([disabled])'));
    if (!cases.length) return;
    var libelle = bouton.querySelector('span');
    function maj() {
      var toutes = cases.every(function (c) { return c.checked; });
      bouton.setAttribute('aria-pressed', toutes ? 'true' : 'false');
      libelle.textContent = toutes ? 'Décocher tout le monde sur cette page' : 'Cocher tout le monde sur cette page';
    }
    bouton.hidden = false;
    bouton.addEventListener('click', function () {
      var cocher = !cases.every(function (c) { return c.checked; });
      cases.forEach(function (c) { c.checked = cocher; });
      maj();
    });
    liste.addEventListener('change', maj);
    maj();
  });
})();
