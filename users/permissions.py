# Available permissions for User model
USER_PERMISSIONS = {
    "user.view": "View users",
    "user.create": "Create users",
    "user.update": "Update users",
    "user.delete": "Delete users",
}
# All available permissions
AVAILABLE_PERMISSIONS = {
    **USER_PERMISSIONS,
}
# Initial permissions for existing profiles
def get_initial_user_permissions(profile_name):
    normalized_name = (
        profile_name.strip().casefold().replace(" ", "")
        if profile_name else ""
    )

    # Admin and Super Admin
    if normalized_name in ["admin", "superadmin"]:
        return [
            "user.view",
            "user.create",
            "user.update",
            "user.delete",
        ]

    # All other profiles:
    # View permitted users and update own user record.
    return [
        "user.view",
        "user.update",
    ]
# Check whether user has a specific permission
def has_permission(user, permission_code):
    profile = getattr(user, "profile", None)
    if not profile:
        return False
    assigned_permissions = profile.permissions or []
    return permission_code in assigned_permissions



