from django.shortcuts import render


def liste(request):
    request.section = "participants"
    return render(request, "core/erreur.html", {"titre": "En construction", "texte": ""})


creer = liste


def fiche(request, uuid):
    return liste(request)
