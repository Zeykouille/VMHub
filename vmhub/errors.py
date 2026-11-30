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


class NodeUnavailableError(VMHubError):
    code = "node_unavailable"


class RemoteError(VMHubError):
    """Erreur renvoyée par un Agent : on conserve son code et son statut HTTP."""

    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code = code
        self.status = status


def http_status(exc: VMHubError) -> int:
    """Statut HTTP correspondant à une erreur métier (utilisé par le Server et par l'Agent)."""
    if isinstance(exc, RemoteError):
        return exc.status
    if isinstance(exc, RefNotFoundError | NotARepositoryError):
        return 404
    if isinstance(exc, OperationRefusedError | RefExistsError):
        return 409
    if isinstance(exc, InvalidRefNameError | AmbiguousRefError):
        return 400
    if isinstance(exc, NodeUnavailableError):
        return 503
    return 500
