from django.core.exceptions import ValidationError


class CharacterClassesValidator:
    """Au moins trois types de caractères parmi : minuscules, majuscules, chiffres, autres."""

    def validate(self, password, user=None):
        classes = [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
        if sum(classes) < 3:
            raise ValidationError(
                "Le mot de passe doit mélanger au moins trois sortes de caractères : minuscules, majuscules, "
                "chiffres, signes.",
                code="password_classes",
            )

    def get_help_text(self):
        return "Au moins 12 caractères, avec au moins trois sortes : minuscules, majuscules, chiffres, signes."
