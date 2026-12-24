from datetime import timedelta
import secrets
from django.conf import settings
from django.contrib.auth.hashers import make_password, check_password
from django.core.mail import send_mail
from django.utils import timezone
from rest_framework.exceptions import ValidationError
import logging
from .models import User,ProjectMapping,ProjectTask, ProjectSubTask
from django.db.models import Q
from django.utils.dateparse import parse_date
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.apps import apps

def generate_and_send_otp(user, subject, message_prefix):
    otp = f"{secrets.randbelow(900000) + 100000}"
    now = timezone.now()
    user.otp_hash = make_password(otp)
    user.otp_created_at = now
    user.otp_expires_at = now + timedelta(minutes=5)
    user.save(update_fields=[
        "otp_hash",
        "otp_created_at",
        "otp_expires_at",
    ])
    send_mail(
        subject=subject,
        message=f"{message_prefix}{otp}. It expires in 5 minutes.",
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )
def validate_user_otp(user, otp):
    if (
        not user.otp_hash
        or not user.otp_expires_at
        or user.otp_expires_at <= timezone.now()
    ):
        return False

    return check_password(otp, user.otp_hash)

def send_limited_otp(user, subject, message):
    now = timezone.now()
    # Start a new 12-hour window
    if (
        user.otp_request_window_start is None
        or now >= user.otp_request_window_start + timedelta(hours=12)
    ):
        user.otp_request_count = 0
        user.otp_request_window_start = now

    # Maximum 3 OTP requests
    if user.otp_request_count >= 3:
        retry_time = user.otp_request_window_start + timedelta(hours=12)
        raise ValidationError(
                    f"You have exceeded the maximum number of OTP requests. "
        f"Please try again after {retry_time.strftime('%d-%m-%Y %I:%M %p')}."
        )

    # Send OTP
    generate_and_send_otp(user, subject, message)
    # Increase count after successful send
    user.otp_request_count += 1
    user.save(update_fields=[
        "otp_request_count",
        "otp_request_window_start",
    ])

def generate_unique_username(email):
    base = email.split("@")[0][:140] # build a unique username from the part of the email before @
    username = base
    counter = 1
    while User.objects.filter(username__iexact=username).exists():
        username = f"{base}{counter}"
        counter += 1
    return username


def can_update_project(user, project, data):
    profile_name = (
        user.profile.name.strip().casefold().replace(" ", "")
        if user.profile else ""
    )
    allowed_fields = {'project_status','description','attachments'}
    requested_fields = set(data.keys())
    # Super Admin can update all fields of all projects
    if profile_name == 'superadmin':
        return True
    # Admin
    if profile_name == 'admin':
        # Admin can update all fields of non-Super Admin-created projects
        if not project.created_by or not is_super_admin(project.created_by):
            return True
        # Admin can update only selected fields of Super Admin-created projects
        return requested_fields.issubset(allowed_fields)
    # Manager can update only their own managed projects
    if profile_name == 'manager':
        if project.manager_id == user.id:
            return requested_fields.issubset(allowed_fields)

    return False

def can_delete_project(user, project):
    profile_name = (
        user.profile.name.strip().casefold().replace(" ", "")
        if user.profile else ""
    )
    # Super Admin can delete all projects
    if profile_name == 'superadmin':
        return True
    # Admin cannot delete Super Admin-created projects
    if profile_name == 'admin':
        if project.created_by and is_super_admin(project.created_by):
            return False

        return project.created_by_id == user.id
    # Other roles cannot delete projects
    return False



def send_team_leader_project_email(mapping_id, manager_id):
    try:
        mapping = ProjectMapping.objects.select_related(
            'project',
            'project__project_type',
            'project__project_status'
        ).prefetch_related('team_leaders').get(id=mapping_id)
        project = mapping.project
        manager = User.objects.get(id=manager_id)
        for team_leader in mapping.team_leaders.all():
            if not team_leader.email:
                logging.warning(
                    f"Email not available for Team Leader ID {team_leader.id}"
                )
                continue
            team_leader_name = (
                f"{team_leader.first_name} {team_leader.last_name}"
            ).strip() or "Team Leader"
            manager_name = (
                f"{manager.first_name} {manager.last_name}"
            ).strip() or manager.email
            project_type = (
                project.project_type.name
                if project.project_type else "Not specified"
            )
            project_status = (
                project.project_status.name
                if project.project_status else "Not specified"
            )
            subject = f"New Project Assigned - {project.project_title}"
            message = f"""
Hi {team_leader_name},
A new project has been assigned to you.
Project: {project.project_title}
Description: {project.description or 'Not provided'}
Type: {project_type}
Status: {project_status}
Start Date: {project.start_date}
Expected Completion: {project.date_of_completion or 'Not specified'}
Assigned By: {manager_name}
Please review the project details and coordinate with your Manager for further instructions.
Best Regards,
Project Management Team
"""
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[team_leader.email],
                fail_silently=False
            )

    except Exception:
        logging.getLogger(__name__).exception(
            "Team Leader project assignment email failed."
        )

def is_admin_or_super_admin(user):
    return (
        user.profile is not None
        and user.profile.name.strip().casefold()
        in ['admin', 'super admin']
    )
def is_super_admin(user):
    return (
        user.profile is not None
        and user.profile.name.strip().casefold() == 'super admin'
    )

def is_admin(user):
    return (
        user.profile is not None
        and user.profile.name.strip().casefold() == 'admin'
    )

def exclude_super_admin_created(queryset, field='created_by'):
    return queryset.filter(
        Q(**{f'{field}__isnull': True}) |
        Q(**{f'{field}__profile__isnull': True}) |
        ~Q(**{f'{field}__profile__name__iexact': 'Super Admin'})
    )

def apply_task_filters(request, tasks):
    params = request.query_params

    # ID filters
    id_filters = {
        'id': 'id',
        'project': 'project_id',
        'assign_to': 'assign_to_id',
        'assign_by': 'assign_by_id',
        'created_by': 'created_by_id',
    }

    for param, field in id_filters.items():
        value = params.get(param)

        if value:
            if not value.isdigit():
                raise ValueError(
                    f'{param} must be a valid integer ID.'
                )

            tasks = tasks.filter(**{field: int(value)})

    # Status filter
    status_value = params.get('status')

    if status_value:
        tasks = tasks.filter(
            status__name__iexact=status_value.strip()
        )

    # Title filter
    title = params.get('title')

    if title:
        tasks = tasks.filter(
            title__icontains=title.strip()
        )

    # Description filter
    description = params.get('description')

    if description:
        tasks = tasks.filter(
            description__icontains=description.strip()
        )

    # Search in title and description
    search = params.get('search')

    if search:
        search = search.strip()

        tasks = tasks.filter(
            Q(title__icontains=search) |
            Q(description__icontains=search)
        )

    # Exact date filters
    exact_date_filters = [
        'deadline_date',
        'completion_date',
    ]

    for field in exact_date_filters:
        value = params.get(field)

        if value:
            date_value = parse_date(value)

            if not date_value:
                raise ValueError(
                    f'{field} must be in YYYY-MM-DD format.'
                )

            tasks = tasks.filter(
                **{field: date_value}
            )

    # Date range filters
    date_ranges = {
        'deadline_from': 'deadline_date__gte',
        'deadline_to': 'deadline_date__lte',
        'completion_from': 'completion_date__gte',
        'completion_to': 'completion_date__lte',
        'created_from': 'created_at__date__gte',
        'created_to': 'created_at__date__lte',
        'updated_from': 'modified_at__date__gte',
        'updated_to': 'modified_at__date__lte',
    }

    for param, lookup in date_ranges.items():
        value = params.get(param)

        if value:
            date_value = parse_date(value)

            if not date_value:
                raise ValueError(
                    f'{param} must be in YYYY-MM-DD format.'
                )

            tasks = tasks.filter(
                **{lookup: date_value}
            )

    return tasks
def can_update_task(user, task, data):
    profile_name = (
        user.profile.name.strip().casefold().replace(" ", "")
        if user.profile else ""
    )

    allowed_fields = {'description', 'status'}
    requested_fields = set(data.keys())

    # Super Admin: All fields update kar sakta hai
    if profile_name == 'superadmin':
        return True

    # Admin
    if profile_name == 'admin':
        creator_profile = (
            task.created_by.profile.name.strip().casefold().replace(" ", "")
            if task.created_by and task.created_by.profile
            else ""
        )

        # Super Admin-created task: only description and status
        if creator_profile == 'superadmin':
            return requested_fields.issubset(allowed_fields)

        # Other users-created task: all fields
        return True

    # Manager
    if profile_name == 'manager':
        # Manager project ka assigned manager hona chahiye
        if task.project.manager_id != user.id:
            return False

        creator_profile = (
            task.created_by.profile.name.strip().casefold().replace(" ", "")
            if task.created_by and task.created_by.profile
            else ""
        )

        # Manager ya Team Leader-created task: all fields
        if creator_profile in ['manager', 'teamleader']:
            return True

        # Super Admin, Admin ya kisi other user-created task:
        # only description and status
        return requested_fields.issubset(allowed_fields)

    # Team Leader: only own-created task update kar sakta hai
    if profile_name == 'teamleader':
        is_mapped = ProjectMapping.objects.filter(
            project=task.project,
            team_leaders=user
        ).exists()
        return (
            is_mapped
            and task.created_by_id == user.id
        )
        

    # Developer: assigned task ka only status update kar sakta hai
    if profile_name == 'developer':
        return (
            task.assign_to_id == user.id
            and requested_fields.issubset({'status'})
        )

    # Client, HR and other profiles: no permission
    return False


def get_accessible_subtasks(user, queryset):
    profile_name = (
    user.profile.name.strip().casefold().replace(" ", "")
    if user.profile else ""
)
    #   profile_name = self.get_profile_name(request.user)
    # profile_name = (
    #     user.profile.name.strip().casefold().replace(" ", "")
    #     if user.profile else ""
    # )
    # Admin and Super Admin: All SubTasks
    if profile_name in ['admin', 'superadmin']:
        return queryset

    # Super Admin: All SubTasks
    # if profile_name == 'superadmin':
    #     return queryset

    # # Admin: All except Super Admin created SubTasks
    # if profile_name == 'admin':
    #     return queryset.exclude(
    #         Q(created_by__profile__name__iexact='Super Admin') |
    #         Q(created_by__profile__name__iexact='SuperAdmin')
    #     )

    # Manager: Own created + Team Leaders created SubTasks
    if profile_name == 'manager':
        return queryset.filter(
            Q(created_by=user) |
            Q(created_by__profile__name__iexact='Team Leader') |
            Q(created_by__profile__name__iexact='TeamLeader')
        ).distinct()

    # Team Leader: Only own created SubTasks
    if profile_name == 'teamleader':
        return queryset.filter(
           task__project__project_mapping__team_leaders=user,
            created_by=user 
        )

    # Developer: Assigned SubTasks
    if profile_name == 'developer':
        return queryset.filter(
            assign_to=user
        )

    return queryset.none()



def get_profile_name(user):
    profile = getattr(user, 'profile', None)
    return (
        profile.name.strip().casefold().replace(" ", "")
        if profile else ""
    )

def has_modify_subtask_permission(user, subtask, data):
    profile_name = get_profile_name(user)
    allowed_fields = {'description', 'status'}
    requested_fields = set(data.keys())

    # Super Admin: All fields
    if profile_name == 'superadmin':
        return True

    # Admin
    if profile_name == 'admin':
        creator_profile = get_profile_name(subtask.created_by)

        if creator_profile == 'superadmin':
            return False

        return True

    # Manager
    if profile_name == 'manager':
        if subtask.task.project.manager_id != user.id:
            return False

        if subtask.created_by_id == user.id:
            return True

        return requested_fields.issubset(allowed_fields)

    # Team Leader
    if profile_name == 'teamleader':
        is_mapped = ProjectMapping.objects.filter(
            project=subtask.task.project,
            team_leaders=user
        ).exists()

        return (
            is_mapped
            and subtask.created_by_id == user.id
        )

    # if profile_name == 'teamleader':
    #     return subtask.created_by_id == user.id

    # Developer
    if profile_name == 'developer':
        return (
            subtask.assign_to_id == user.id
            and requested_fields.issubset({'status'})
        )

    return False


def has_delete_subtask_permission(user, subtask):
    profile_name = get_profile_name(user)
    # Super Admin
    if profile_name == 'superadmin':
        return True

    # Admin
    if profile_name == 'admin':
        creator_profile = get_profile_name(subtask.created_by)
        return creator_profile != 'superadmin'

    # Manager
    if profile_name == 'manager':

        if subtask.created_by_id == user.id:
            return True

        creator_profile = get_profile_name(subtask.created_by)

        if (
            creator_profile == 'teamleader'
            and subtask.task.project.manager_id == user.id
        ):
            return True

        return False

    # Team Leader
    if profile_name == 'teamleader':
        is_mapped = ProjectMapping.objects.filter(
            project=subtask.task.project,
            team_leaders=user
        ).exists()
        return (
            is_mapped
            and subtask.created_by_id == user.id
        )
    return False

    # if profile_name == 'teamleader':
    #     return subtask.created_by_id == user.id

    # return False

def clear_teamleader_assignments(mapping, teamleader_ids):

    project = mapping.project

    # Clear Task assign_by
    ProjectTask.objects.filter(
        project=project,
        assign_by_id__in=teamleader_ids
    ).update(assign_by=None)

    # Clear SubTask assign_by
    ProjectSubTask.objects.filter(
        task__project=project,
        assign_by_id__in=teamleader_ids
    ).update(assign_by=None)

    # Clear Developer assign_by history
    assign_by = mapping.assign_by or {}

    developers_history = assign_by.get("developers", {})

    for developer_id, assigned_by in developers_history.items():

        if isinstance(assigned_by, dict):

            user_id = assigned_by.get("user_id")

            if user_id is not None and int(user_id) in teamleader_ids:
                assigned_by["user_id"] = None

        elif assigned_by is not None and int(assigned_by) in teamleader_ids:
            developers_history[developer_id] = None

    assign_by["developers"] = developers_history

    mapping.assign_by = assign_by
    mapping.save(update_fields=["assign_by"])


# Dynamic permission helpers

def normalize_profile_name(user):
    profile = getattr(user, "profile", None)
    if not profile:
        return ""
    return (
        profile.name.strip()
        .casefold()
        .replace(" ", "")
    )


def is_super_admin_user(user):
    return normalize_profile_name(user) == "superadmin"


def is_admin_user(user):
    return normalize_profile_name(user) == "admin"


def get_permission_codename(action):
    
    # API action ko Django permission codename se map karta hai.
    
    action_mapping = {
        "view": "view",
        "create": "add",
        "add": "add",
        "update": "change",
        "partial_update": "change",
        "change": "change",
        "delete": "delete",
        "mass_update": "mass_update",
        "mass_delete": "mass_delete",
    }

    return action_mapping.get(action)


def get_model_permission(model_name, action):
    
    # Model aur action ke basis par Django Permission object return karta hai.
    codename_action = get_permission_codename(action)
    if not codename_action:
        return None
    try:
        model = apps.get_model("users", model_name)
    except LookupError:
        return None

    content_type = ContentType.objects.get_for_model(model)
    codename = f"{codename_action}_{model._meta.model_name}"
    return Permission.objects.filter(
        content_type=content_type,
        codename=codename
    ).first()

def has_model_permission(user, model_name, action):
    if not user or not user.is_authenticated:
        return False
    if is_super_admin_user(user):
        return True
    profile = getattr(user, "profile", None)
    if not profile:
        return False
    # Parent-child permission mapping
    parent_mapping = {
        'contactinfo': ['user'],
        'useraddress': ['user'],
        'projectattachment': ['project'],
        'projecttype': ['project'],
        'projectstatus': ['project'],
        'taskstatus': ['projecttask'],
        'status': [
            'project',
            'projecttask',
            'projectsubtask',
        ],
    }
    # First check direct permission
    permission = get_model_permission(model_name, action)
    if permission and profile.permissions.filter(
        id=permission.id
    ).exists():
        return True
    # Check parent permission
    parent_models = parent_mapping.get(model_name, [])
    for parent_model in parent_models:
        parent_permission = get_model_permission(
            parent_model,
            action
        )
        if parent_permission and profile.permissions.filter(
            id=parent_permission.id
        ).exists():
            return True
    return False


# def has_model_permission(user, model_name, action): 
#     # User ke Profile ke through model permission check karta hai.
#     if not user or not user.is_authenticated:
#         return False
#     # Super Admin gets unrestricted permission access.
#     if is_super_admin_user(user):
#         return True

#     profile = getattr(user, "profile", None)
#     if not profile:
#         return False

#     permission = get_model_permission(model_name, action)
#     if not permission:
#         return False

#     return profile.permissions.filter(
#         id=permission.id
#     ).exists()


def check_model_permission(user, model_name, action):  
    # Permission check ka reusable wrapper.
    return has_model_permission(
        user=user,
        model_name=model_name,
        action=action
    )

def get_profile_permissions(profile):  
    # Profile ke assigned Django permissions return karta hai.
    return profile.permissions.select_related(
        "content_type"
    ).order_by(
        "content_type__model",
        "codename"
    )
def validate_permission_ids(permission_ids):
    # Permission IDs validate karta hai.
    # Duplicate aur invalid IDs reject karta hai.
    if not isinstance(permission_ids, list):
        raise ValueError("Permissions must be provided as a list.")

    if len(permission_ids) != len(set(permission_ids)):
        raise ValueError("Duplicate permission IDs are not allowed.")

    if any(
        isinstance(permission_id, bool)
        or not isinstance(permission_id, int)
        for permission_id in permission_ids
    ):
        raise ValueError("Permission IDs must be integers.")

    permissions = Permission.objects.filter(
        id__in=permission_ids
    )
    if permissions.count() != len(permission_ids):
        raise ValueError("One or more permission IDs are invalid.")

    return permissions

  








