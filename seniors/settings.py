"""Configuration d'Activités Seniors.

Toute la configuration propre à un serveur passe par des variables d'environnement
(fichier /etc/seniors/seniors.env en production, chargé par systemd).
Description complète : docs/exploitation/configuration.md.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "oui", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


# production, recette, dev ou test. Absent = production : on échoue du côté sûr (clé secrète obligatoire,
# cookies sécurisés) plutôt que de démarrer en mode développement par oubli. Une faute de frappe est refusée.
SENIORS_ENV = env("SENIORS_ENV", "production")
if SENIORS_ENV not in {"production", "recette", "dev", "test"}:
    raise ImproperlyConfigured(f"SENIORS_ENV doit valoir production, recette, dev ou test (reçu : {SENIORS_ENV!r}).")
IS_PRODUCTION_LIKE = SENIORS_ENV in {"production", "recette"}

DEBUG = env_bool("SENIORS_DEBUG", SENIORS_ENV == "dev")
# Le mode débogage affiche le détail des erreurs (réglages, requêtes, extraits de code) à tout visiteur : jamais sur
# un serveur ouvert. Refusé au démarrage plutôt que signalé par un simple avertissement de « check --deploy ».
if DEBUG and IS_PRODUCTION_LIKE:
    raise ImproperlyConfigured(
        "SENIORS_DEBUG est interdit en production et en recette : retirez-le de /etc/seniors/seniors.env."
    )

SECRET_KEY = env("SENIORS_SECRET_KEY")
if not SECRET_KEY:
    if IS_PRODUCTION_LIKE:
        raise ImproperlyConfigured(
            "SENIORS_SECRET_KEY est obligatoire en production et en recette "
            "(en développement, définissez SENIORS_ENV=dev)."
        )
    SECRET_KEY = "dev-seulement-cle-non-secrete-a-ne-jamais-utiliser-en-production"

ALLOWED_HOSTS = env_list("SENIORS_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1],testserver")

# Adresse publique du site, utilisée dans les e-mails (sans barre finale).
SENIORS_SITE_URL = env("SENIORS_SITE_URL", "http://localhost:8000").rstrip("/")

try:
    SENIORS_VERSION = (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip() or "inconnue"
except OSError:
    SENIORS_VERSION = "inconnue"
SENIORS_LICENSEE_NAME = env("SENIORS_LICENSEE_NAME", "").strip()

# Liste des fiches anonymisées à la demande des personnes, gardée HORS de la base (identifiants seuls, un par ligne) :
# réappliquée après la restauration d'une copie de sécurité (core/services/effacements.py, scripts/restore.sh).
# En production : dossier d'état propre (StateDirectory=seniors-effacements des unités systemd), seul endroit où
# l'application écrit sur le disque.
# Chemin fixe sur le serveur (le même dans scripts/lib/commun.sh, pour la sauvegarde et la restauration).
SENIORS_FICHIER_EFFACEMENTS = (
    "/var/lib/seniors-effacements/effacements.txt" if IS_PRODUCTION_LIKE
    else env("SENIORS_FICHIER_EFFACEMENTS", str(BASE_DIR / "var" / "effacements.txt"))
)

# Adresses des frontaux (nginx) dont on accepte l'en-tête X-Forwarded-For.
SENIORS_TRUSTED_PROXIES = env_list("SENIORS_TRUSTED_PROXIES", "127.0.0.1,::1")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "accounts",
    "accueil",
    "activites",
    "participants",
    "statistiques",
    "administration",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.ClientIpMiddleware",
    # Paramètres du service lus une seule fois par requête : avant tout ce qui les consulte.
    "core.middleware_parametres.ParametresEnMemoireMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    # Cookie « appareil reconnu » posé après une connexion complète (accounts/appareils.py).
    "accounts.appareils.AppareilReconnuMiddleware",
    "core.middleware.IdleTimeoutMiddleware",
    "core.middleware.LoginRequiredMiddleware",
    # Aperçu « Voir comme » (lecture seule) : après la vérification de connexion, sans effet hors aperçu.
    "core.voir_comme.VoirCommeMiddleware",
]

ROOT_URLCONF = "seniors.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.site",
            ],
            "builtins": ["django.templatetags.static", "core.templatetags.seniors"],
        },
    },
    {
        # Moteur des e-mails en texte brut : pas d'échappement HTML.
        "NAME": "text",
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"autoescape": False, "builtins": ["core.templatetags.seniors"]},
    },
]

WSGI_APPLICATION = "seniors.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("SENIORS_DB_NAME", "seniors"),
        "USER": env("SENIORS_DB_USER", "postgres" if not IS_PRODUCTION_LIKE else "seniors"),
        "PASSWORD": env("SENIORS_DB_PASSWORD", ""),
        "HOST": env("SENIORS_DB_HOST", "localhost" if not IS_PRODUCTION_LIKE else ""),
        "PORT": env("SENIORS_DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "CONN_HEALTH_CHECKS": True,
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "core.Agent"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accueil:jour"

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

# Recommandation CNIL : au moins 12 caractères de plusieurs types, renforcé par la double authentification.
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("email", "nom_complet")},
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "accounts.validators.CharacterClassesValidator"},
    # Mots de passe courants en français, mots du contexte, répétitions, mots de passe compromis connus (AUT-03).
    {"NAME": "accounts.validators.MotDePasseCourantValidator"},
]
# Fichier d'empreintes SHA-1 de mots de passe compromis (une par ligne) : celui livré avec l'application par défaut ;
# la DSI peut en indiquer un plus complet, posé sur le serveur (aucun appel extérieur).
SENIORS_EMPREINTES_COMPROMISES = env("SENIORS_EMPREINTES_COMPROMISES", "")

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
_STATIC_DEFAUT = BASE_DIR / ("static_collected" if IS_PRODUCTION_LIKE else "var/static")
STATIC_ROOT = Path(env("SENIORS_STATIC_ROOT", str(_STATIC_DEFAUT)))
if IS_PRODUCTION_LIKE:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
    }

# Clé qui chiffre les secrets de double authentification (TOTP) et hache les codes de secours
# (core/chiffrement.py). Hors de la base : une copie de la base ne suffit pas à fabriquer les codes.
# Obligatoire en production et en recette ; en développement et en test, dérivée de SECRET_KEY si vide.
SENIORS_TOTP_KEY = env("SENIORS_TOTP_KEY", "")
if IS_PRODUCTION_LIKE and len(SENIORS_TOTP_KEY) < 32:
    raise ImproperlyConfigured("SENIORS_TOTP_KEY (32 caractères au moins) est obligatoire en production et en recette.")
if IS_PRODUCTION_LIKE and (not env("SENIORS_ALLOWED_HOSTS") or not env("SENIORS_SITE_URL")):
    raise ImproperlyConfigured(
        "SENIORS_ALLOWED_HOSTS et SENIORS_SITE_URL sont obligatoires en production et en recette "
        "(nom du site et adresse publique, ex. https://seniors.exemple.fr)."
    )

# --- Sessions et cookies -------------------------------------------------
SESSION_COOKIE_NAME = "seniors_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 10 * 3600  # une journée de travail au plus
SESSION_EXPIRE_AT_BROWSER_CLOSE = False  # tablette installée : la session survit à la mise en veille
CSRF_COOKIE_NAME = "seniors_csrf"
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "core.views.csrf_failure"

if IS_PRODUCTION_LIKE:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SENIORS_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(env("SENIORS_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
    CSRF_TRUSTED_ORIGINS = [SENIORS_SITE_URL]

# HSTS sans « includeSubDomains » ni « preload » : les autres sous-domaines de la collectivité ne dépendent pas de
# cette application et ne doivent pas être contraints par elle. Choix volontaire, documenté dans
# docs/securite/mesures.md.
SILENCED_SYSTEM_CHECKS = ["security.W005", "security.W021"]

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# --- Messagerie ----------------------------------------------------------
DEFAULT_FROM_EMAIL = env("SENIORS_MAIL_FROM", "Service Seniors <noreply@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
EMAIL_HOST = env("SENIORS_SMTP_HOST", "localhost")
EMAIL_PORT = int(env("SENIORS_SMTP_PORT", "587"))
EMAIL_HOST_USER = env("SENIORS_SMTP_USER", "")
EMAIL_HOST_PASSWORD = env("SENIORS_SMTP_PASSWORD", "")
EMAIL_USE_TLS = env_bool("SENIORS_SMTP_STARTTLS", EMAIL_PORT == 587)
EMAIL_USE_SSL = env_bool("SENIORS_SMTP_SSL", EMAIL_PORT == 465)
# Court : une messagerie qui ne répond plus ne retient la minuterie d'envoi que quelques secondes, une seule fois
# par passe (une connexion par passe, passe arrêtée au premier échec du serveur : core/services/emails.py,
# envoyer_file). Aucun e-mail ne part pendant une requête (core/services/emails_agents.py).
EMAIL_TIMEOUT = 5
if SENIORS_ENV == "dev" and not env("SENIORS_SMTP_HOST"):
    # En développement, les e-mails sont écrits dans var/mail au lieu d'être envoyés.
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    EMAIL_FILE_PATH = BASE_DIR / "var" / "mail"
else:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

# --- Annuaire LDAP / Active Directory (facultatif) ------------------------
# SENIORS_LDAP_URI vide (par défaut) = fonction absente. Valeurs lues telles quelles : accounts/directory.py
# les contrôle (une valeur fautive ferme la fonction sans empêcher le site de démarrer). SENIORS_LDAP_URI : un serveur,
# ou plusieurs séparés par des espaces (les suivants servent de secours, dans l'ordre).
SENIORS_LDAP_URI = env("SENIORS_LDAP_URI", "")
SENIORS_LDAP_CA_FILE = env("SENIORS_LDAP_CA_FILE", "")
# Vide (ou « oui ») : LDAPS (adresses ldaps://). « starttls » : StartTLS (adresses ldap://, port 389), certificat
# vérifié aussi. « non » : liaison EN CLAIR vers des adresses ldap://, seulement sur décision de la DSI (mots de passe
# en clair sur le réseau) et jusqu'à SENIORS_LDAP_EN_CLAIR_JUSQUAU (AAAA-MM-JJ, trois mois au plus ; obligatoire) :
# docs/exploitation/annuaire-ldap.md.
SENIORS_LDAP_TLS = env("SENIORS_LDAP_TLS", "")
SENIORS_LDAP_EN_CLAIR_JUSQUAU = env("SENIORS_LDAP_EN_CLAIR_JUSQUAU", "")
SENIORS_LDAP_BIND_DN = env("SENIORS_LDAP_BIND_DN", "")
SENIORS_LDAP_BIND_PASSWORD = env("SENIORS_LDAP_BIND_PASSWORD", "")
SENIORS_LDAP_BASE_DN = env("SENIORS_LDAP_BASE_DN", "")
SENIORS_LDAP_USER_FILTER = env("SENIORS_LDAP_USER_FILTER", "")
SENIORS_LDAP_LOGIN_ATTRIBUTE = env("SENIORS_LDAP_LOGIN_ATTRIBUTE", "")

# --- Compte Microsoft de la collectivité (OpenID Connect, Entra ID ; facultatif) ---
# SENIORS_OIDC_ISSUER vide (par défaut) = fonction absente. Contrôles dans accounts/oidc.py.
SENIORS_OIDC_ISSUER = env("SENIORS_OIDC_ISSUER", "")
SENIORS_OIDC_CLIENT_ID = env("SENIORS_OIDC_CLIENT_ID", "")
SENIORS_OIDC_CLIENT_SECRET = env("SENIORS_OIDC_CLIENT_SECRET", "")
SENIORS_OIDC_TENANT_ID = env("SENIORS_OIDC_TENANT_ID", "")
SENIORS_OIDC_TRUST_MFA = env_bool("SENIORS_OIDC_TRUST_MFA", False)
SENIORS_OIDC_CA_FILE = env("SENIORS_OIDC_CA_FILE", "")

# --- Journalisation (vers journald en production) ------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(levelname)s %(name)s %(message)s"}},
    # Le jeton du lien personnel d'annulation n'apparaît jamais dans les journaux (core/logs.py).
    "filters": {"masquer_jetons": {"()": "core.logs.MasquerJetons"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple", "filters": ["masquer_jetons"]}
    },
    "root": {"handlers": ["console"], "level": env("SENIORS_LOG_LEVEL", "INFO")},
    "loggers": {"django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False}},
}

if SENIORS_ENV == "test":
    import tempfile

    # Chaque lancement des tests écrit sa propre liste, jamais celle du poste de développement.
    SENIORS_FICHIER_EFFACEMENTS = str(Path(tempfile.mkdtemp(prefix="seniors-tests-")) / "effacements.txt")
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    LOGGING["root"]["level"] = "CRITICAL"
