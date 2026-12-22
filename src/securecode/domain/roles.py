"""Authoritative role vocabulary for the SecureCode B2B boundary.

Platform operation and customer organization administration are distinct
concerns. Customer authority is represented by a membership in one
organization with an explicit role.
"""

from typing import Final

PLATFORM_ADMIN: Final = "platform_admin"
ORGANIZATION_OWNER: Final = "organization_owner"
ORGANIZATION_ADMIN: Final = "organization_admin"
ANALYST: Final = "analyst"
VIEWER: Final = "viewer"

USER_ROLES: Final = frozenset({PLATFORM_ADMIN, ORGANIZATION_OWNER, ORGANIZATION_ADMIN, ANALYST, VIEWER})
CUSTOMER_ROLES: Final = frozenset({ORGANIZATION_OWNER, ORGANIZATION_ADMIN, ANALYST, VIEWER})
ORG_MANAGEMENT_ROLES: Final = frozenset({ORGANIZATION_OWNER, ORGANIZATION_ADMIN})
ORG_READ_ROLES: Final = frozenset({ORGANIZATION_OWNER, ORGANIZATION_ADMIN, ANALYST, VIEWER})

ROLE_LABELS: Final = {
    PLATFORM_ADMIN: "Administrador de plataforma",
    ORGANIZATION_OWNER: "Propietario de organizacion",
    ORGANIZATION_ADMIN: "Administrador de organizacion",
    ANALYST: "Auditor de seguridad",
    VIEWER: "Solo lectura",
}

# Values written by SecureCode before ORG-001 introduced the explicit
# platform/customer vocabulary. Keeping this narrow compatibility map at the
# domain boundary prevents legacy rows from crashing response validation while a
# database migration is being applied. Unknown values are deliberately not
# coerced so data-integrity problems remain visible instead of granting access.
LEGACY_ROLE_ALIASES: Final = {
    "admin": PLATFORM_ADMIN,
    "auditor": ANALYST,
    "owner": ORGANIZATION_OWNER,
    "member": ANALYST,
}


def canonical_role(role: str | None) -> str | None:
    """Return the current role name for an explicit legacy alias."""
    if role is None:
        return None
    return LEGACY_ROLE_ALIASES.get(role, role)


def is_platform_admin(role: str | None) -> bool:
    return canonical_role(role) == PLATFORM_ADMIN


def is_organization_owner(role: str | None) -> bool:
    return canonical_role(role) == ORGANIZATION_OWNER


def is_organization_admin(role: str | None) -> bool:
    return canonical_role(role) == ORGANIZATION_ADMIN


def can_manage_organization(role: str | None) -> bool:
    return canonical_role(role) in ORG_MANAGEMENT_ROLES


def can_read_organization(role: str | None) -> bool:
    return canonical_role(role) in ORG_READ_ROLES


def is_read_only_org_role(role: str | None) -> bool:
    return canonical_role(role) == VIEWER
