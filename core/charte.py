"""Charte visuelle : couleurs des activités et pictogrammes (repris du prototype).

Les couleurs passent par des classes CSS (« c-vert », « c-prune »…) et jamais par un attribut « style » :
la politique de sécurité du contenu (CSP) interdit les styles en ligne. Chaque couleur a sa teinte claire
(fond du pictogramme) ; les deux sont définies dans core/static/core/seniors.css.
"""

# clé → (libellé, couleur, teinte claire). Contraste de la couleur sur blanc ≥ 4,5:1 (niveau AA).
COULEURS = {
    "vert": ("Vert", "#2c6a50", "#e3f1e8"),
    "prune": ("Prune", "#6b3a5e", "#f3e7f0"),
    "bleu": ("Bleu", "#335a8a", "#e5edf8"),
    "olive": ("Olive", "#566d1c", "#eef3dc"),
    "ocre": ("Ocre", "#9a5810", "#fbeedb"),
    "brique": ("Brique", "#7b3a2c", "#f8e6e1"),
    "ardoise": ("Ardoise", "#4a5560", "#e9edf0"),
    "sarcelle": ("Sarcelle", "#1f6670", "#e0f1f2"),
}
COULEUR_CHOICES = [(cle, valeurs[0]) for cle, valeurs in COULEURS.items()]

# Tracés SVG 24 × 24 (traits simples), repris du prototype. Les pictogrammes d'activité commencent par « a_ ».
ICONES = {
    "home": '<path d="M3 11.5 12 4l9 7.5"/><path d="M5.5 10v10h13V10"/><path d="M10 20v-5.5h4V20"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    "users": '<circle cx="9" cy="8.5" r="3.5"/><path d="M2.8 20c.8-3.6 3.3-5.6 6.2-5.6s5.4 2 6.2 5.6"/>'
    '<circle cx="17" cy="9" r="2.7"/><path d="M16.6 14.4c2.5.2 4.2 2 4.8 4.8"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4.5 21c.9-4.3 3.8-6.6 7.5-6.6s6.6 2.3 7.5 6.6"/>',
    "userPlus": '<circle cx="10" cy="8" r="4"/><path d="M2.8 21c.9-4.3 3.6-6.6 7.2-6.6 1.6 0 3 .4 4.2 1.3"/>'
    '<path d="M19 14v6M16 17h6"/>',
    "userMinus": '<circle cx="10" cy="8" r="4"/><path d="M2.8 21c.9-4.3 3.6-6.6 7.2-6.6 1.6 0 3 .4 4.2 1.3"/>'
    '<path d="M16 17h6"/>',
    "chart": '<path d="M3.5 20.5h17"/><rect x="5.5" y="11" width="3" height="7" rx="1"/>'
    '<rect x="10.5" y="5.5" width="3" height="12.5" rx="1"/><rect x="15.5" y="13" width="3" height="5" rx="1"/>',
    "shield": '<path d="M12 3 19.5 6v5.6c0 4.4-3.1 8-7.5 9.4-4.4-1.4-7.5-5-7.5-9.4V6z"/><path d="m9 12 2 2 4-4"/>',
    "sliders": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
    "history": '<path d="M3.5 12a8.5 8.5 0 1 0 2.8-6.3"/><path d="M3.5 4.5v4h4"/><path d="M12 8v4.2l2.8 1.8"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "x": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "pin": '<path d="M12 21s-6.5-5.9-6.5-11a6.5 6.5 0 0 1 13 0c0 5.1-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.4"/>',
    "arrowL": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "arrowR": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "arrowUp": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "chevR": '<path d="m9.5 5.5 6.5 6.5-6.5 6.5"/>',
    "chevL": '<path d="m14.5 5.5-6.5 6.5 6.5 6.5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2.2"/><path d="M8.2 10.5V8a3.8 3.8 0 0 1 7.6 0v2.5"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.8v.2"/>',
    "help": '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .8-1 1.6v.4M12 16.8v.2"/>',
    "alert": '<path d="M12 3.8 21 19.5H3z"/><path d="M12 10v4.5M12 17v.2"/>',
    "list": '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><circle cx="4.6" cy="6.5" r="1.1"/>'
    '<circle cx="4.6" cy="12" r="1.1"/><circle cx="4.6" cy="17.5" r="1.1"/>',
    "phone": '<path d="M6 3.8h3.2l1.6 4.4-2.1 1.3a11 11 0 0 0 5.8 5.8l1.3-2.1 4.4 1.6V18a2.2 2.2 0 0 1-2.2 '
    '2.2A15.5 15.5 0 0 1 3.8 6 2.2 2.2 0 0 1 6 3.8z"/>',
    "mail": '<rect x="3.5" y="5.5" width="17" height="13" rx="2.2"/><path d="m4 7.5 8 5.5 8-5.5"/>',
    "card": '<rect x="3" y="5.5" width="18" height="13" rx="2.2"/><circle cx="8.5" cy="11" r="2"/>'
    '<path d="M5.8 16c.5-1.4 1.5-2.1 2.7-2.1s2.2.7 2.7 2.1M14 10h4M14 13.5h3"/>',
    "star": '<path d="m12 3.6 2.6 5.3 5.8.8-4.2 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.8v2.1M12 19.1v2.1M4.4 4.4l1.5 1.5M18.1 18.1l1.5 1.5M2.8 '
    '12h2.1M19.1 12h2.1M4.4 19.6l1.5-1.5M18.1 5.9l1.5-1.5"/>',
    "eye": '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    "download": '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 20h14"/>',
    "edit": '<path d="M4 20h4.2L19 9.2 14.8 5 4 15.8z"/><path d="m13.5 6.3 4.2 4.2"/>',
    "hourglass": '<path d="M6.5 3.5h11M6.5 20.5h11"/><path d="M8 3.5c0 4.2 4 4.8 4 8.5s-4 4.3-4 8.5M16 3.5c0 '
    '4.2-4 4.8-4 8.5s4 4.3 4 8.5"/>',
    "door": '<path d="M13.5 3.5h5.5v17h-5.5"/><path d="M3.5 12h11M10.5 8l4 4-4 4"/>',
    "refresh": '<path d="M20 12a8 8 0 1 1-2.3-5.7"/><path d="M20 4v4.5h-4.5"/>',
    "note": '<path d="M5 3.5h10l4 4v13H5z"/><path d="M14.5 3.5v4.5H19M8.5 12.5h7M8.5 16h5"/>',
    "sparkle": '<path d="M12 3.5c.7 4.2 2.3 5.8 6.5 6.5-4.2.7-5.8 2.3-6.5 6.5-.7-4.2-2.3-5.8-6.5-6.5 4.2-.7 '
    '5.8-2.3 6.5-6.5z"/>',
    "building": '<path d="M4 20.5V6.5l8-3 8 3v14"/><path d="M2.5 20.5h19M9 20.5v-4h6v4M8.5 9.5h1M14.5 9.5h1M8.5 '
    '13h1M14.5 13h1"/>',
    "tablet": '<rect x="5" y="2.5" width="14" height="19" rx="2.6"/><path d="M10.8 18h2.4"/>',
    "wifiOff": '<path d="M3.6 9.6a12.3 12.3 0 0 1 16.8 0M6.8 13.1a7.8 7.8 0 0 1 10.4 0M9.9 16.5a3.2 3.2 0 0 1 4.2 0"/><circle cx="12" cy="19.6" r=".9"/><path d="M4 4l16 16"/>',
    "logout": '<rect x="4" y="3.5" width="9" height="17" rx="1.5"/><circle cx="10.2" cy="12" r=".6"/><path d="M15 12h6M18.5 9l2.5 3-2.5 3"/>',
    "trash": '<path d="M3.8 6.8h16.4M9.2 6.8V4.2h5.6v2.6"/><rect x="6.2" y="6.8" width="11.6" height="13.7" rx="2.2"/><path d="M10 10.8v5.8M14 10.8v5.8"/>',
    "repeat": '<path d="M18.8 8.6A7.6 7.6 0 0 0 5.3 7.9"/><path d="M5 3.8v4.3h4.3"/><path d="M5.2 15.4a7.6 7.6 0 0 0 13.5.7"/><path d="M19 20.2v-4.3h-4.3"/>',
    # pictogrammes d'activité
    "a_gym": '<circle cx="12" cy="4.6" r="2.1"/><path d="M4 9.2 12 10l8-.8M12 10v5l-3.8 5.5M12 15l3.8 5.5"/>',
    "a_memo": '<path d="M9 18.5h6M10 21.5h4"/><path d="M12 2.8a6.2 6.2 0 0 0-3.7 11.2c.6.5 1 1.2 1 2v.5h5.4V16c0-.8.4-1.5 '
    '1-2A6.2 6.2 0 0 0 12 2.8z"/>',
    "a_num": '<rect x="5" y="2.5" width="14" height="19" rx="2.6"/><path d="M10.8 18h2.4"/><path d="M8.5 8.5h7M8.5 '
    '12h4.5"/>',
    "a_walk": '<path d="M8 3.8c1.6 0 2.4 1.8 2.4 4s-.8 4-2.4 4-2.4-1.8-2.4-4 .8-4 2.4-4z"/><path d="M6.6 '
    '14.5h2.8v1.7a1.4 1.4 0 0 1-2.8 0z"/><path d="M16 7.8c1.6 0 2.4 1.8 2.4 4s-.8 4-2.4 4-2.4-1.8-2.4-4 .8-4 '
    '2.4-4z"/><path d="M14.6 18.5h2.8v.4a1.4 1.4 0 0 1-2.8 0z"/>',
    "a_food": '<path d="M12 7.2c-1.6-1.4-6.2-1.8-7 2.7-.8 4.3 1.8 11.4 4.6 11.4 1.1 0 1.4-.6 2.4-.6s1.3.6 2.4.6c2.8 '
    '0 5.4-7.1 4.6-11.4-.8-4.5-5.4-4.1-7-2.7z"/><path d="M12 7.2c0-2 1-3.5 3-4.2"/>',
    "a_conf": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.6 11.2a6.4 6.4 0 0 0 12.8 0M12 17.6V21M8.6 '
    '21h6.8"/>',
    "a_art": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.2 0 1.8-.9 1.8-1.8 0-1.4-1.3-1.6-1.3-2.9 0-1 .8-1.8 1.8-1.8h2.2a4 '
    '4 0 0 0 4-4C20.5 6.3 16.7 3.5 12 3.5z"/><circle cx="7.8" cy="11" r="1.2"/><circle cx="10.5" cy="7.3" r="1.2"/>'
    '<circle cx="15" cy="7.6" r="1.2"/>',
    "a_music": '<path d="M10.5 17.2V4.3l7.7 2.3v3.1l-7.7-2.3"/><ellipse cx="7.6" cy="17.2" rx="2.9" ry="2.4"/>',
    "a_book": '<path d="M4 5.5c2.7-1.3 5.3-1.3 8 0v14c-2.7-1.3-5.3-1.3-8 0z"/><path d="M12 5.5c2.7-1.3 5.3-1.3 8 '
    '0v14c-2.7-1.3-5.3-1.3-8 0"/>',
    "a_games": '<rect x="4" y="4" width="16" height="16" rx="3"/><circle cx="8.5" cy="8.5" r="1.2"/><circle cx="15.5" '
    'cy="15.5" r="1.2"/><circle cx="12" cy="12" r="1.2"/>',
}

PICTOGRAMMES = [
    ("a_gym", "Gymnastique"),
    ("a_memo", "Mémoire"),
    ("a_num", "Numérique"),
    ("a_walk", "Marche"),
    ("a_food", "Nutrition"),
    ("a_conf", "Conférence"),
    ("a_art", "Arts"),
    ("a_music", "Musique"),
    ("a_book", "Lecture"),
    ("a_games", "Jeux"),
]
