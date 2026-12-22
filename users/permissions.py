from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from rest_framework.exceptions import PermissionDenied

ACTIONS = (
    "view",
    "create",
    "update",
    "partial_update",
    "delete",
    "mass_update",
    "mass_delete",
)
AVAILABLE_PERMISSIONS = {
    "user": ACTIONS,
    "status": ACTIONS,
    "project": ACTIONS,
    "project_mapping": ACTIONS,
    "project_task": ACTIONS,
    "project_subtask": ACTIONS,
    "task_comment": ACTIONS,
    "profile": ACTIONS,
    "client": ACTIONS,
    "project_type": ACTIONS,
    "project_attachment": ACTIONS,
}


MODEL_PERMISSION_MAP = {
    "user": None,
    "status": "status",
    "project": "project",
    "project_mapping": "projectmapping",
    "project_task": "projecttask",
    "project_subtask": "projectsubtask",
    "task_comment": "taskcomment",
    "profile": "profile",
    "client": "client",
    "project_type": "projecttype",
    "project_attachment": "projectattachment",
}


FULL_ACCESS_ROLES = {"superadmin", "admin"}


# Approved default permissions
DEFAULT_ROLE_PERMISSIONS = {
    "superadmin": {
        model: {action: True for action in ACTIONS}
        for model in AVAILABLE_PERMISSIONS
    },

    "admin": {
        model: {action: True for action in ACTIONS}
        for model in AVAILABLE_PERMISSIONS
    },
    "manager": {
        "user": {
            "view": True,
            "create": False,
            "update": True,
            "partial_update": True,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "status": {
            "view": True,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project": {
            "view": True,
            "create": False,
            "update": True,
            "partial_update": True,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_mapping": {
            "view": True,
            "create": True,
            "update": True,
            "partial_update": True,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_task": {
            "view": True,
            "create": True,
            "update": True,
            "partial_update": True,
            "delete": True,
            "mass_update": True,
            "mass_delete": True,
        },
        "project_subtask": {
            "view": True,
            "create": True,
            "update": True,
            "partial_update": True,
            "delete": True,
            "mass_update": True,
            "mass_delete": True,
        },
        "task_comment": {
            "view": True,
            "create": True,
            "update": True,
            "partial_update": True,
            "delete": True,
            "mass_update": False,
            "mass_delete": False,
        },
        "profile": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "client": {
            "view": True,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_type": {
            "view": True,
            "create": True,
            "update": True,
            "partial_update": True,
            "delete": True,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_attachment": {
            "view": True,
            "create": True,
            "update": False,
            "partial_update": False,
            "delete": True,
            "mass_update": False,
            "mass_delete": False,
        },
    }, 
    "teamleader": {
    "user": {
        "view": True,
        "create": False,
        "update": True,
        "partial_update": True,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "status": {
        "view": True,
        "create": False,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project": {
        "view": True,
        "create": False,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project_mapping": {
        "view": True,
        "create": True,
        "update": True,
        "partial_update": True,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project_task": {
        "view": True,
        "create": True,
        "update": True,
        "partial_update": True,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project_subtask": {
        "view": True,
        "create": True,
        "update": True,
        "partial_update": True,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "task_comment": {
        "view": True,
        "create": True,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "profile": {
        "view": False,
        "create": False,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "client": {
        "view": False,
        "create": False,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project_type": {
        "view": False,
        "create": False,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project_attachment": {
        "view": False,
        "create": False,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
},
    "developer": {
    "user": {
        "view": True,
        "create": False,
        "update": True,
        "partial_update": True,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project": {
        "view": True,
        "create": False,
        "update": False,
        "partial_update": False,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project_task": {
        "view": True,
        "create": False,
        "update": True,
        "partial_update": True,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
    "project_subtask": {
        "view": True,
        "create": False,
        "update": True,
        "partial_update": True,
        "delete": False,
        "mass_update": False,
        "mass_delete": False,
    },
},  

    "client": {
        "user": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "status": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project": {
            "view": True,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_mapping": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_task": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_subtask": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "task_comment": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "profile": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "client": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_type": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
        "project_attachment": {
            "view": False,
            "create": False,
            "update": False,
            "partial_update": False,
            "delete": False,
            "mass_update": False,
            "mass_delete": False,
        },
    },
}


def normalize_role(role):
    return (
        role.strip()
        .casefold()
        .replace(" ", "")
    )


def get_user_role(user):
    profile = getattr(user, "profile", None)

    if not profile:
        return ""

    return normalize_role(profile.name)


def get_model_class(model):
    if model not in MODEL_PERMISSION_MAP:
        return None

    if model == "user":
        return get_user_model()

    model_name = MODEL_PERMISSION_MAP[model]

    try:
        return apps.get_model("users", model_name)
    except (LookupError, ValueError):
        return None


def get_permission_codename(model, action):
    if model not in AVAILABLE_PERMISSIONS:
        return None

    if action not in AVAILABLE_PERMISSIONS[model]:
        return None

    model_class = get_model_class(model)

    if not model_class:
        return None

    model_name = model_class._meta.model_name

    action_map = {
        "view": "view",
        "create": "add",
        "update": "change",
        "delete": "delete",
    }

    if action in action_map:
        return f"{action_map[action]}_{model_name}"

    return f"{action}_{model_name}"


def get_permission_object(model, action):
    codename = get_permission_codename(model, action)

    if not codename:
        return None

    model_class = get_model_class(model)

    if not model_class:
        return None

    content_type = ContentType.objects.get_for_model(model_class)

    permission, created = Permission.objects.get_or_create(
        content_type=content_type,
        codename=codename,
        defaults={
            "name": (
                f"Can {action.replace('_', ' ')} "
                f"{model.replace('_', ' ')}"
            )
        },
    )

    return permission


def get_role_group(profile):
    return Group.objects.filter(
        name__iexact=profile.name.strip()
    ).first()


def get_group_permissions(group):
    result = {}
    if group is None:
        group_permission_ids = set()
    else:
        group_permission_ids = set(
            group.permissions.values_list("id", flat=True)
        )

    for model, actions in AVAILABLE_PERMISSIONS.items():
        result[model] = {}

        model_class = get_model_class(model)

        if not model_class:
            for action in actions:
                result[model][action] = False
            continue

        content_type = ContentType.objects.get_for_model(model_class)

        permissions = Permission.objects.filter(
            content_type=content_type,
        )

        permission_map = {
            permission.codename: permission.id
            for permission in permissions
        }

        for action in actions:
            codename = get_permission_codename(model, action)
            permission_id = permission_map.get(codename)

            result[model][action] = (
                permission_id in group_permission_ids
                if permission_id else False
            )

    return result



def sync_role_permissions():
    """
    Create/update Groups and save default permissions
    for all existing Profiles.
    """

    Profile = apps.get_model("users", "Profile")

    for profile in Profile.objects.all():
        role = normalize_role(profile.name)

        group = get_role_group(profile)

        if group is None:
            group = Group.objects.create(
                name=profile.name.strip()
            )

        role_permissions = DEFAULT_ROLE_PERMISSIONS.get(
            role,
            {}
        )

        selected_permissions = []

        for model, actions in AVAILABLE_PERMISSIONS.items():
            model_permissions = role_permissions.get(model, {})

            for action in actions:
                if model_permissions.get(action, False):
                    permission = get_permission_object(
                        model,
                        action
                    )

                    if permission:
                        selected_permissions.append(permission)

        group.permissions.set(selected_permissions)

    return True

def has_model_permission(user, model, action):
    role = get_user_role(user)
    if not role:
        return False
    if role in FULL_ACCESS_ROLES:
        return True
    codename = get_permission_codename(model, action)
    if not codename:
        return False
    profile = getattr(user, "profile", None)
    if not profile:
        return False

    group = get_role_group(profile)
    if not group:
        return False
    model_class = get_model_class(model)
    if not model_class:
        return False

    content_type = ContentType.objects.get_for_model(model_class)

    permission = Permission.objects.filter(
        content_type=content_type,
        codename=codename,
    ).first()

    if not permission:
        return False

    return group.permissions.filter(
        id=permission.id
    ).exists()


def check_model_permission(user, model, action):
    if not has_model_permission(user, model, action):
        raise PermissionDenied(
            f"You do not have permission to "
            f"{action.replace('_', ' ')} "
            f"{model.replace('_', ' ')}."
        )






