from django.shortcuts import render


def semaine(request):
    request.section = "activites"
    return render(request, "core/erreur.html", {"titre": "En construction", "texte": ""})
