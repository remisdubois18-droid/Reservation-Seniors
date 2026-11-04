from django.shortcuts import render


def accueil(request):
    request.section = "statistiques"
    return render(request, "core/erreur.html", {"titre": "En construction", "texte": ""})
