"""Accessibilité des formulaires, du clavier et des messages (audit du 21 décembre 2026, ACC-03 à ACC-08)."""

import re
from pathlib import Path

from django import forms
from django.conf import settings
from django.template.loader import render_to_string
from django.test import Client
from django.urls import reverse

from core import timeutils
from core.middleware import SESSION_ACTIVITE, SESSION_CONNEXION_LE
from core.models import Parametres
from core.tests.fabriques import TestAvecHeure, connecter, creer_agent

STATIQUE = Path(settings.BASE_DIR) / "core" / "static" / "core"
CSS = (STATIQUE / "seniors.css").read_text(encoding="utf8")
JS = (STATIQUE / "seniors.js").read_text(encoding="utf8")
FIN_DE_SESSION = (STATIQUE / "fin-de-session.js").read_text(encoding="utf8")
HORS_CONNEXION = (Path(settings.BASE_DIR) / "accueil" / "static" / "accueil" / "hors-connexion.js").read_text(
    encoding="utf8")


class Exemple(forms.Form):
    nom = forms.CharField(label="Nom", help_text="Comme sur la carte.")
    jours = forms.MultipleChoiceField(label="Jours", choices=[("lu", "Lundi"), ("ma", "Mardi")],
                                      widget=forms.CheckboxSelectMultiple, help_text="Un jour au moins.")
    cache = forms.CharField(widget=forms.HiddenInput)

    def clean(self):
        raise forms.ValidationError("Vérifiez le formulaire.")


class ChampsRelies(TestAvecHeure):
    """ACC-03 : aide et erreur reliées au champ ; résumé en haut avec des liens vers les champs."""

    def setUp(self):
        super().setUp()
        self.form = Exemple(data={})
        self.form.is_valid()

    def test_champ_simple_relie_a_son_aide_et_a_son_erreur(self):
        html = render_to_string("core/_champ.html", {"champ": self.form["nom"]})
        self.assertIn('aria-describedby="id_nom_helptext id_nom_error"', html)
        self.assertIn('aria-invalid="true"', html)
        self.assertIn('id="id_nom_helptext"', html)
        self.assertRegex(html, r'<span class="erreur" id="id_nom_error">[^<]+</span>')

    def test_groupe_de_cases_relie_a_son_aide_et_a_son_erreur(self):
        html = render_to_string("core/_choix.html", {"champ": self.form["jours"]})
        self.assertIn('<fieldset class="field" aria-describedby="id_jours_helptext id_jours_error">', html)
        self.assertIn('<span class="aide" id="id_jours_helptext">', html)
        self.assertIn('<span class="erreur" id="id_jours_error">', html)

    def test_sans_erreur_aucune_reference_vers_un_element_absent(self):
        form = Exemple()
        html = render_to_string("core/_champ.html", {"champ": form["nom"]})
        self.assertNotIn("_error", html)
        html = render_to_string("core/_choix.html", {"champ": form["jours"]})
        self.assertIn('aria-describedby="id_jours_helptext"', html)
        self.assertNotIn("_error", html)

    def test_resume_des_erreurs_avec_liens_vers_les_champs(self):
        html = render_to_string("core/_erreurs_form.html", {"form": self.form})
        self.assertIn('role="alert"', html)
        self.assertIn("Le formulaire contient 4 erreurs :", html)
        self.assertIn("<li>Vérifiez le formulaire.</li>", html)
        self.assertRegex(html, r'<a href="#id_nom">Nom : [^<]+</a>')
        # Groupe de cases : le lien mène à la première case.
        self.assertRegex(html, r'<a href="#id_jours_0">Jours : [^<]+</a>')
        # Champ caché : message sans lien ni nom de champ technique.
        self.assertNotIn('href="#id_cache"', html)

    def test_rien_sans_erreur(self):
        self.assertEqual(render_to_string("core/_erreurs_form.html", {"form": Exemple()}).strip(), "")


class PagesAvecErreur(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("administrateur"))

    def test_titre_prefixe_et_resume_en_haut_du_formulaire(self):
        page = self.client.post(reverse("accounts:changer_mot_de_passe"), {"mot_de_passe": "x"}).content.decode()
        self.assertRegex(page, r"<title>Erreur : Changer mon mot de passe")
        self.assertIn('class="notice r mb20 resume-erreurs" role="alert"', page)
        self.assertLess(page.index("resume-erreurs"), page.index('name="actuel"'))
        self.assertRegex(page, r'<a href="#id_actuel">')

    def test_titre_sans_prefixe_sans_erreur(self):
        page = self.client.get(reverse("accounts:changer_mot_de_passe")).content.decode()
        self.assertRegex(page, r"<title>Changer mon mot de passe")
        self.assertNotIn("resume-erreurs", page)

    def test_un_seul_prefixe_sur_le_texte_d_information(self):
        page = self.client.post(reverse("administration:texte_information"), {"x": "1"}).content.decode()
        self.assertEqual(page.count("Erreur : "), page.count("<title>Erreur : "))


class ClavierEtContrastes(TestAvecHeure):
    def test_lien_d_evitement_visible_au_focus(self):
        """ACC-04"""
        self.assertRegex(CSS, r"\.sr:focus,\.sr:focus-visible\{position:static;width:auto;height:auto;[^}]*clip:auto")

    def test_focus_jamais_sous_la_barre_du_pointage(self):
        """ACC-04"""
        self.assertIn("html:has(.pt-bar){scroll-padding-bottom:", CSS)
        self.assertIn("scroll-padding-top:", CSS)
        self.assertRegex(CSS, r"@media \(max-height:500px\)\{\.app-header,\.pt-bar\{position:static\}")

    def test_contour_des_champs_assez_contraste(self):
        """ACC-07 : contour des champs et des boutons Présent/Absent à 3:1 au moins sur blanc."""
        couleur = re.search(r"--line-strong:(#[0-9a-f]{6})", CSS).group(1)
        self.assertGreaterEqual(contraste(couleur, "#ffffff"), 3)
        self.assertRegex(CSS, r"\.choix label\{[^}]*border:2px solid var\(--line-strong\)")

    def test_mentions_sans_transparence(self):
        """ACC-07 : « Pointage à 14 h », « Séance annulée »… lisibles."""
        regle = re.search(r"\.btn\.is-disabled\{([^}]*)\}", CSS).group(1)
        self.assertNotIn("opacity", regle)
        self.assertNotRegex(CSS, r"\.is-disabled[^{]*\{[^}]*opacity")


class Messages(TestAvecHeure):
    """ACC-05 : messages annoncés, erreurs gardées jusqu'à leur fermeture, bouton « Fermer »."""

    def test_zone_videe_puis_remplie_apres_un_delai(self):
        self.assertIn("function messagesDuServeur()", JS)
        self.assertIn("DELAI_ANNONCE", JS)
        self.assertNotIn("fondreMessages", JS)

    def test_erreurs_gardees_et_bouton_fermer(self):
        self.assertIn("var persistant = genre === 'error' || genre === 'warning';", JS)
        self.assertIn("if (persistant) return;", JS)
        self.assertIn("fermer.textContent = 'Fermer';", JS)
        self.assertIn("t.setAttribute('role', 'alert')", JS)

    def test_messages_du_pointage_hors_connexion_passent_par_le_script_commun(self):
        self.assertIn("window.SeniorsMessage(texte, genre); return;", HORS_CONNEXION)


class PointageHorsConnexion(TestAvecHeure):
    """ACC-06 : même balisage que l'écran en ligne, focus remis sur le titre (test complet : e2e/hors_connexion.js)."""

    def test_balisage(self):
        self.assertIn("boutons.setAttribute('role', 'radiogroup');", HORS_CONNEXION)
        self.assertIn("boutons.setAttribute('aria-label', nomAffiche(p));", HORS_CONNEXION)
        self.assertNotIn("✓", HORS_CONNEXION)
        self.assertNotIn("✕", HORS_CONNEXION)
        self.assertIn("svg.setAttribute('aria-hidden', 'true');", HORS_CONNEXION)
        self.assertIn("titre.setAttribute('tabindex', '-1');", HORS_CONNEXION)


class AvertissementAvantLaFin(TestAvecHeure):
    """ACC-08 : la page connaît le temps restant ; « Rester connecté » compte comme une activité ; rien ne
    prolonge la durée maximale d'une session."""

    def setUp(self):
        super().setUp()
        self.client = Client()
        connecter(self.client, creer_agent("agent"))
        self.maintenant_s = int(timeutils.now().timestamp())

    def regler_session(self, activite_il_y_a, connexion_il_y_a=None):
        session = self.client.session
        session[SESSION_ACTIVITE] = self.maintenant_s - activite_il_y_a
        if connexion_il_y_a is not None:
            session[SESSION_CONNEXION_LE] = self.maintenant_s - connexion_il_y_a
        session.save()

    def test_page_recoit_le_temps_restant_et_l_adresse_de_maintien(self):
        page = self.client.get(reverse("accueil:jour"), follow=True).content.decode()
        self.assertIn('data-limite="3600"', page)
        self.assertIn('data-restant="3600"', page)
        self.assertIn(f'data-maintien="{reverse("core:maintien_session")}"', page)

    def test_lecture_automatique_ne_prolonge_pas(self):
        self.regler_session(58 * 60)
        reponse = self.client.get(reverse("core:maintien_session"), HTTP_ACCEPT="application/json",
                                  HTTP_X_SENIORS_AUTOMATIQUE="1")
        self.assertEqual(reponse.json(), {"restant": 120})
        self.assertEqual(reponse["Cache-Control"], "no-store")
        self.assertEqual(self.client.session[SESSION_ACTIVITE], self.maintenant_s - 58 * 60)

    def test_rester_connecte_compte_comme_une_activite(self):
        self.regler_session(58 * 60)
        reponse = self.client.get(reverse("core:maintien_session"), HTTP_ACCEPT="application/json")
        self.assertEqual(reponse.json(), {"restant": 3600})
        self.assertEqual(self.client.session[SESSION_ACTIVITE], self.maintenant_s)

    def test_delai_d_inactivite_reglable_pris_en_compte(self):
        Parametres.objects.filter(pk=1).update(inactivite_minutes=30)
        self.regler_session(10 * 60)
        reponse = self.client.get(reverse("core:maintien_session"), HTTP_ACCEPT="application/json",
                                  HTTP_X_SENIORS_AUTOMATIQUE="1")
        self.assertEqual(reponse.json(), {"restant": 20 * 60})

    def test_duree_maximale_jamais_prolongee(self):
        self.regler_session(5 * 60, connexion_il_y_a=settings.SESSION_COOKIE_AGE - 90)
        reponse = self.client.get(reverse("core:maintien_session"), HTTP_ACCEPT="application/json")
        self.assertEqual(reponse.json(), {"restant": 90})

    def test_session_expiree_repond_401(self):
        self.regler_session(61 * 60)
        reponse = self.client.get(reverse("core:maintien_session"), HTTP_ACCEPT="application/json",
                                  HTTP_X_SENIORS_AUTOMATIQUE="1")
        self.assertEqual(reponse.status_code, 401)

    def test_personne_connectee_401(self):
        reponse = Client().get(reverse("core:maintien_session"), HTTP_ACCEPT="application/json")
        self.assertEqual(reponse.status_code, 401)

    def test_ecriture_refusee(self):
        self.assertEqual(self.client.post(reverse("core:maintien_session")).status_code, 405)

    def test_fenetre_dans_le_script_commun(self):
        self.assertIn("titre.textContent = 'Votre session va se fermer';", FIN_DE_SESSION)
        self.assertIn("rester.textContent = 'Rester connecté';", FIN_DE_SESSION)
        self.assertIn("var AVANCE = 120;", FIN_DE_SESSION)
        self.assertIn("entetes['X-Seniors-Automatique'] = '1';", FIN_DE_SESSION)


def contraste(a, b):
    def luminance(c):
        rgb = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    clair, sombre = sorted((luminance(a), luminance(b)), reverse=True)
    return (clair + 0.05) / (sombre + 0.05)
