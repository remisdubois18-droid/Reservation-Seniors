"""E-mails créés par l'administration : à l'inscription, avant et après la séance, jamais deux fois, jamais pour
l'historique, plus envoyés une fois suspendus ou supprimés."""

import datetime as dt

from django.core import mail

from core import timeutils
from core.models import EmailAutomatique, EmailEnFile, EnvoiAutomatique, Inscription, ModeleEmail
from core.services import emails, emails_automatiques, pointage, seances
from core.services import inscriptions as regles
from core.tests.fabriques import (
    TestAvecHeure,
    corps_envoye,
    creer_activite,
    creer_agent,
    creer_participant,
    creer_seance,
    ensemble,
    inscrire_direct,
    jeton_de,
)

M = EmailAutomatique.Moment
D = EmailAutomatique.Destinataires
P = EmailAutomatique.Portee
S = Inscription.Statut


def creer_email(nom="Infos pratiques", moment=M.AVANT, delai=2, unite="jours", **extra):
    return EmailAutomatique.objects.create(
        nom=nom, moment=moment, delai=None if moment == M.INSCRIPTION else delai, unite=unite,
        sujet="{activite} : {date}", corps="Bonjour {prenom},\n{seances}\nÀ bientôt, {service}.",
        actif_depuis=timeutils.now(), **extra,
    )


def envoyes(email):
    return EmailEnFile.objects.filter(code=email.code, est_copie=False)


class ALInscription(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("agent")
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")
        self.email = creer_email(moment=M.INSCRIPTION)

    def test_un_e_mail_a_l_inscription(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 19))
        regles.inscrire(self.agent, self.marie, seance)
        message = envoyes(self.email).get()
        self.assertEqual(message.sujet, "Gym douce : jeudi 19 novembre")
        self.assertIn("Bonjour Marie,\n- jeudi 19 novembre de 10h00 à 11h00", message.corps)
        self.assertEqual(message.destinataire, "marie@exemple.fr")
        self.assertTrue(EnvoiAutomatique.objects.filter(email=self.email, participant=self.marie,
                                                        seance=seance).exists())

    def test_meme_si_la_confirmation_est_desactivee(self):
        ModeleEmail.objects.filter(code=ModeleEmail.Code.INSCRIPTION_CONFIRMEE).update(actif=False)
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym))
        self.assertEqual(envoyes(self.email).count(), 1)
        self.assertEqual(EmailEnFile.objects.count(), 1)

    def test_un_seul_e_mail_pour_une_inscription_chaque_semaine(self):
        premiere = creer_seance(self.gym, date=dt.date(2026, 11, 12))
        creer_seance(self.gym, date=dt.date(2026, 11, 19))
        creer_seance(self.gym, date=dt.date(2026, 11, 26))
        regles.inscrire_serie(self.agent, self.marie, premiere, dt.date(2026, 11, 30))
        message = envoyes(self.email).get()
        self.assertEqual(message.corps.count("\n- "), 3)
        self.assertEqual(EnvoiAutomatique.objects.filter(email=self.email).count(), 3)

    def test_liste_d_attente_puis_inscrite(self):
        seance = creer_seance(self.gym, capacite=1)
        occupante = inscrire_direct(creer_participant(), seance)
        regles.inscrire(self.agent, self.marie, seance)
        self.assertFalse(envoyes(self.email).exists())
        regles.retirer(self.agent, occupante, justifie=True)
        self.assertEqual(envoyes(self.email).get().participant, self.marie)

    def test_pas_deux_fois_pour_la_meme_seance(self):
        seance = creer_seance(self.gym)
        inscription = regles.inscrire(self.agent, self.marie, seance)
        regles.retirer(self.agent, inscription, justifie=True)
        regles.inscrire(self.agent, self.marie, seance)
        self.assertEqual(envoyes(self.email).count(), 1)

    def test_activites_et_sites_concernes(self):
        yoga = creer_activite("Yoga", ens=ensemble("Université du Temps de Vivre"))
        self.email.portee = P.ACTIVITES
        self.email.save()
        self.email.activites.set([yoga])
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym))
        self.assertFalse(envoyes(self.email).exists())
        regles.inscrire(self.agent, self.marie, creer_seance(yoga, date=dt.date(2026, 11, 13)))
        self.assertEqual(envoyes(self.email).count(), 1)
        self.email.portee = P.SITES
        self.email.save()
        self.email.sites.set([ensemble()])
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 14)))
        self.assertEqual(envoyes(self.email).count(), 2)

    def test_suspendu_ou_sans_adresse(self):
        sans_email = creer_participant()
        regles.inscrire(self.agent, sans_email, creer_seance(self.gym))
        self.email.actif = False
        self.email.save()
        regles.inscrire(self.agent, self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 13)))
        self.assertFalse(envoyes(self.email).exists())


class AvantLaSeance(TestAvecHeure):
    def setUp(self):
        super().setUp()
        self.agent = creer_agent("agent")
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.gym = creer_activite("Gym douce")
        self.email = creer_email(moment=M.AVANT, delai=2, unite="jours")

    def test_envoye_au_bon_moment_et_une_seule_fois(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 12))  # jeudi 10 h : envoi mardi 10 h
        inscrire_direct(self.marie, seance)
        self.assertEqual(emails_automatiques.preparer(), 0)
        self.regler_heure(2026, 11, 10, 10, 1)
        self.assertEqual(emails_automatiques.preparer(), 1)
        self.assertEqual(emails_automatiques.preparer(), 0)
        self.assertEqual(envoyes(self.email).get().sujet, "Gym douce : jeudi 12 novembre")

    def test_en_heures(self):
        self.email.delai, self.email.unite = 3, "heures"
        self.email.save()
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(13, 0), fin=(14, 0)))
        self.assertEqual(emails_automatiques.preparer(), 0)  # 9h40 : plus de 3 h avant 13 h
        self.regler_heure(2026, 11, 10, 10, 1)
        self.assertEqual(emails_automatiques.preparer(), 1)

    def test_inscrite_apres_le_moment_prevu(self):
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(15, 0), fin=(16, 0)))
        self.assertEqual(emails_automatiques.preparer(), 1)

    def test_ni_seance_commencee_ni_annulee_ni_attente(self):
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(9, 0), fin=(11, 0)))
        annulee = creer_seance(self.gym, date=dt.date(2026, 11, 11))
        inscrire_direct(self.marie, annulee)
        seances.annuler(self.agent, annulee, "Salle indisponible")
        inscrire_direct(creer_participant(email="jean@exemple.fr"), creer_seance(self.gym), statut=S.EN_ATTENTE)
        self.assertEqual(emails_automatiques.preparer(), 0)

    def test_autre_activite_non_concernee(self):
        self.email.portee = P.ACTIVITES
        self.email.save()
        self.email.activites.set([creer_activite("Yoga")])
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 11)))
        self.assertEqual(emails_automatiques.preparer(), 0)

    def test_seance_modifiee_avant_le_depart(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11))
        inscrire_direct(self.marie, seance)
        emails_automatiques.preparer()
        ancien = envoyes(self.email).get()
        seances.modifier(self.agent, seance, dt.time(15, 0), dt.time(16, 0), seance.lieu, None, seance.capacite)
        ancien.refresh_from_db()
        self.assertEqual(ancien.statut, EmailEnFile.Statut.INUTILE)
        self.assertEqual(emails_automatiques.preparer(), 1)
        nouveau = envoyes(self.email).get(statut=EmailEnFile.Statut.A_ENVOYER)
        self.assertIn("de 15h00 à 16h00", nouveau.corps)

    def test_plus_envoye_si_suspendu_ou_desinscrite(self):
        seance = creer_seance(self.gym, date=dt.date(2026, 11, 11))
        inscription = inscrire_direct(self.marie, seance)
        jean = creer_participant(email="jean@exemple.fr")
        inscrire_direct(jean, seance)
        emails_automatiques.preparer()
        regles.retirer(self.agent, inscription, justifie=True)
        emails.envoyer_file()
        self.assertEqual([m.to for m in mail.outbox], [["jean@exemple.fr"]])
        self.assertEqual(envoyes(self.email).get(participant=self.marie).statut, EmailEnFile.Statut.INUTILE)

    def test_suspendu_avant_l_envoi(self):
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 11)))
        emails_automatiques.preparer()
        EmailAutomatique.objects.filter(pk=self.email.pk).update(actif=False)
        emails.envoyer_file()
        self.assertEqual(mail.outbox, [])

    def test_lien_d_annulation(self):
        self.email.corps = "Bonjour {prenom}.\n{annulation}"
        self.email.copie_service = True
        self.email.save()
        emails.Parametres.objects.update(adresse_service="seniors@exemple.fr")
        inscrire_direct(self.marie, creer_seance(self.gym, date=dt.date(2026, 11, 11)))
        emails_automatiques.preparer()
        jeton = jeton_de(self.marie)
        self.assertIn(f"/annuler/{jeton}/", corps_envoye(envoyes(self.email).get()))
        copie = EmailEnFile.objects.get(code=self.email.code, est_copie=True)
        self.assertNotIn(jeton, corps_envoye(copie))


class ApresLaSeance(TestAvecHeure):
    """Mardi 10 novembre 2026, 9 h 40 ; l'e-mail est mis en service à ce moment-là."""

    def setUp(self):
        super().setUp()
        self.agent = creer_agent("agent")
        self.marie = creer_participant(prenom="Marie", email="marie@exemple.fr")
        self.jean = creer_participant(prenom="Jean", email="jean@exemple.fr")
        self.gym = creer_activite("Gym douce")
        # Hier, lundi 9 novembre de 10 h à 11 h : l'e-mail « 1 jour après » part aujourd'hui à 11 h.
        self.seance = creer_seance(self.gym, date=dt.date(2026, 11, 9))
        inscrire_direct(self.marie, self.seance)
        inscrire_direct(self.jean, self.seance)

    def email(self, destinataires, **extra):
        return creer_email("Merci de votre venue", moment=M.APRES, delai=1, unite="jours",
                           destinataires=destinataires, **extra)

    def pointer(self):
        pointage.valider(self.agent, self.seance, {self.marie.pk: True, self.jean.pk: False})

    def test_aux_presents_le_lendemain(self):
        email = self.email(D.PRESENTS)
        self.pointer()
        self.assertEqual(emails_automatiques.preparer(), 0)
        self.regler_heure(2026, 11, 10, 11, 1)
        self.assertEqual(emails_automatiques.preparer(), 1)
        self.assertEqual(envoyes(email).get().participant, self.marie)
        self.assertEqual(emails_automatiques.preparer(), 0)

    def test_aux_absents(self):
        email = self.email(D.ABSENTS)
        self.pointer()
        self.regler_heure(2026, 11, 10, 11, 1)
        emails_automatiques.preparer()
        self.assertEqual(envoyes(email).get().participant, self.jean)

    def test_a_tous_les_inscrits_sans_attendre_le_pointage(self):
        email = self.email(D.INSCRITS)
        self.regler_heure(2026, 11, 10, 11, 1)
        self.assertEqual(emails_automatiques.preparer(), 2)
        self.assertEqual(envoyes(email).count(), 2)

    def test_attend_le_pointage_au_plus_sept_jours(self):
        email = self.email(D.PRESENTS)
        self.regler_heure(2026, 11, 10, 11, 1)
        self.assertEqual(emails_automatiques.preparer(), 0)  # pas encore de pointage
        self.regler_heure(2026, 11, 16, 9, 0)
        self.pointer()
        self.assertEqual(emails_automatiques.preparer(), 1)
        autre = creer_seance(self.gym, date=dt.date(2026, 11, 10), debut=(14, 0), fin=(15, 0))
        inscrire_direct(self.marie, autre)
        self.regler_heure(2026, 11, 19, 9, 0)  # plus de 7 jours après l'heure prévue (11 novembre 15 h)
        pointage.valider(self.agent, autre, {self.marie.pk: True})
        self.assertEqual(emails_automatiques.preparer(), 0)
        self.assertEqual(envoyes(email).count(), 1)

    def test_jamais_pour_l_historique(self):
        self.pointer()
        ancienne = creer_seance(self.gym, date=dt.date(2026, 11, 8))  # envoi prévu hier : avant la mise en service
        inscrire_direct(self.marie, ancienne)
        email = self.email(D.INSCRITS)
        self.regler_heure(2026, 11, 10, 11, 1)
        emails_automatiques.preparer()
        self.assertEqual(set(envoyes(email).values_list("seance", flat=True)), {self.seance.pk})

    def test_ni_seance_annulee_ni_fiche_inactive(self):
        email = self.email(D.INSCRITS)
        self.jean.actif = False
        self.jean.save()
        annulee = creer_seance(self.gym, date=dt.date(2026, 11, 9), debut=(14, 0), fin=(15, 0))
        inscrire_direct(self.marie, annulee)
        seances.Seance.objects.filter(pk=annulee.pk).update(statut=seances.Seance.Statut.ANNULEE)
        self.regler_heure(2026, 11, 10, 16, 0)
        emails_automatiques.preparer()
        self.assertEqual(list(envoyes(email).values_list("participant", "seance")), [(self.marie.pk, self.seance.pk)])

    def test_renvoi_possible_apres_un_echec(self):
        email = self.email(D.INSCRITS)
        self.regler_heure(2026, 11, 10, 11, 1)
        emails_automatiques.preparer()
        message = envoyes(email).first()
        message.statut = EmailEnFile.Statut.ECHEC
        message.save()
        self.assertTrue(emails.peut_etre_renvoye(message))
        message.code = ModeleEmail.Code.RAPPEL_SEANCE
        self.assertFalse(emails.peut_etre_renvoye(message))


class Libelles(TestAvecHeure):
    def test_nom_dans_le_suivi(self):
        email = creer_email("Sortie au musée")
        table = emails_automatiques.libelles()
        self.assertEqual(emails_automatiques.libelle(email.code, table), "Sortie au musée")
        self.assertEqual(emails_automatiques.libelle("rappel_seance", table), "Rappel avant la séance")
        email.delete()
        self.assertIn("supprimé", emails_automatiques.libelle("auto_999", emails_automatiques.libelles()))

    def test_textes_lisibles(self):
        email = creer_email(delai=1, unite="jours")
        self.assertEqual(emails_automatiques.quand(email),
                         "1 jour avant le début de chaque séance, à toutes les personnes inscrites.")
        email.moment, email.delai, email.unite, email.destinataires = M.APRES, 3, "heures", D.ABSENTS
        self.assertIn("3 heures après la fin de chaque séance, aux personnes inscrites qui ne sont pas venues",
                      emails_automatiques.quand(email))
        self.assertEqual(emails_automatiques.activites_concernees(email), "Toutes les activités")
        email.portee = P.ACTIVITES
        self.assertIn("Aucune activité choisie", emails_automatiques.activites_concernees(email))
        sujet, corps = emails_automatiques.apercu(email)
        self.assertEqual(sujet, "Gym douce : jeudi 12 novembre")
        self.assertTrue(corps.startswith("Bonjour Jeanne,\n- jeudi 12 novembre de 10h00 à 11h00"))
