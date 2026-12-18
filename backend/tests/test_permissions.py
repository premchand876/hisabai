from app.core.permissions import Role, has_permission

def test_owner_has_all():
    assert has_permission(Role.OWNER, "reminder:approve")
    assert has_permission(Role.OWNER, "business:manage")

def test_staff_cannot_approve_by_default():
    assert not has_permission(Role.STAFF, "reminder:approve")
    assert has_permission(Role.STAFF, "invoice:read")

def test_explicit_grants_override():
    assert has_permission(Role.STAFF, "reminder:approve", granted=["reminder:approve"])
    assert not has_permission(Role.OWNER, "invoice:read", granted=[])
