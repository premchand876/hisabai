"""Role/permission vocabulary. Enforcement dependencies arrive in Phase 2."""
from enum import Enum

class Role(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    STAFF = "staff"

# Per-membership permission keys (stored as JSON on business_memberships in Phase 2).
PERMISSIONS = (
    "invoice:read", "invoice:write", "payment:read", "payment:record",
    "customer:read", "customer:write", "expense:read", "expense:write",
    "document:upload", "document:read", "reminder:draft", "reminder:approve",
    "report:read", "report:export", "member:manage", "business:manage",
)
ROLE_DEFAULT_PERMISSIONS: dict[Role, tuple[str, ...]] = {
    Role.OWNER: PERMISSIONS,
    Role.ADMIN: tuple(p for p in PERMISSIONS if p != "business:manage"),
    Role.STAFF: ("invoice:read", "customer:read", "payment:read",
                 "expense:read", "document:upload", "document:read", "document:read", "reminder:draft", "report:read"),
}
def has_permission(role: Role, permission: str, granted: list[str] | None = None) -> bool:
    if granted is not None:
        return permission in granted
    return permission in ROLE_DEFAULT_PERMISSIONS.get(role, ())
