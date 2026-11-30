"""Erreurs métier de VMHub.

Chaque erreur porte un message destiné à l'utilisateur et un code court, réutilisé
dans le journal d'audit et dans les réponses de l'API.
"""


class VMHubError(Exception):
    """Erreur de base : message clair pour l'utilisateur + code stable."""

    code = "error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotARepositoryError(VMHubError):
    code = "not_a_repository"


class RepositoryExistsError(VMHubError):
    code = "repository_exists"


class InvalidRefNameError(VMHubError):
    code = "invalid_ref_name"


class RefNotFoundError(VMHubError):
    code = "ref_not_found"


class RefExistsError(VMHubError):
    code = "ref_exists"


class AmbiguousRefError(VMHubError):
    code = "ambiguous_ref"


class CorruptObjectError(VMHubError):
    code = "corrupt_object"


class OperationRefusedError(VMHubError):
    code = "refused"
