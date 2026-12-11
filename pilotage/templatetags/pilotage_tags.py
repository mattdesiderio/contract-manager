from django import template

register = template.Library()


@register.filter
def nom(utilisateur, defaut="Système"):
    """Nom lisible d'un utilisateur, ou une valeur par défaut s'il est absent."""
    if not utilisateur:
        return defaut
    return utilisateur.get_full_name() or utilisateur.username
