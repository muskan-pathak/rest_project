from datetime import timedelta
import secrets
from django.conf import settings
from django.contrib.auth.hashers import make_password, check_password
from django.core.mail import send_mail
from django.utils import timezone
from rest_framework.exceptions import ValidationError
import logging
from .models import User,ProjectMapping

# def generate_and_send_otp(user, subject, message_prefix):
#     otp = f"{secrets.randbelow(900000) + 100000}"
#     now = timezone.now()

#     user.otp_hash = make_password(otp)
#     user.otp_created_at = now
#     user.otp_expires_at = now + timedelta(minutes=5)
#     user.otp_is_used = False

#     user.save(update_fields=[
#         "otp_hash",
#         "otp_created_at",
#         "otp_expires_at",
#         "otp_is_used",
#     ])

#     send_mail(
#         subject=subject,
#         message=f"{message_prefix}{otp}. It expires in 5 minutes.",
#         from_email=settings.DEFAULT_FROM_EMAIL,
#         recipient_list=[user.email],
#         fail_silently=False,
#     )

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


# def validate_user_otp(user, otp):
#     if (
#         not user.otp_hash
#         or not user.otp_expires_at
#         or user.otp_is_used
#         or user.otp_expires_at <= timezone.now()
#     ):
#         return False

#     return check_password(otp, user.otp_hash)






# def send_limited_otp(user, subject, message):
#     now = timezone.now()

#     # Check whether the user is already blocked
#     if user.otp_blocked_until and now < user.otp_blocked_until:
#         raise ValidationError(
#             "You have exceeded the maximum number of OTP requests. "
#             "Please try again after 12 hours."
#         )

#     # Start a new 12-hour window when needed
#     if (
#         user.otp_request_window_start is None
#         or now >= user.otp_request_window_start + timedelta(hours=12)
#     ):
#         user.otp_request_count = 0
#         user.otp_request_window_start = now
#         user.otp_blocked_until = None

#     # Block requests after 3 successful sends
#     if user.otp_request_count >= 3:
#         user.otp_blocked_until = now + timedelta(hours=12)
#         user.save(update_fields=[
#             "otp_request_count",
#             "otp_request_window_start",
#             "otp_blocked_until",
#         ])
#         raise ValidationError(
#             "You have exceeded the maximum number of OTP requests. "
#             "Please try again after 12 hours."
#         )

#     # Send OTP and count the successful send
#     generate_and_send_otp(user, subject, message)

#     user.otp_request_count += 1
#     user.save(update_fields=[
#         "otp_request_count",
#         "otp_request_window_start",
#         "otp_blocked_until",
#     ])


def generate_unique_username(email):
    """Build a unique username from the part of the email before '@'."""
    from .models import User

    base = email.split("@")[0][:140]
    username = base
    counter = 1

    while User.objects.filter(username__iexact=username).exists():
        username = f"{base}{counter}"
        counter += 1
    return username

def can_update_project(user, project):
    profile_name = (
        user.profile.name.strip().casefold()
        if user.profile else ""
    )
    if profile_name in ['super admin', 'admin']:
        return True
    if profile_name == 'manager':
        return project.manager_id == user.id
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

# def can_update_project(user, project):
#     profile_name = (
#         user.profile.name.strip().casefold()
#         if user.profile else ""
#     )
#     # Super Admin and Admin can update all projects
#     if profile_name in ['super admin', 'admin']:
#         return True
#     # Manager can update only assigned projects
#     if profile_name == 'manager':
#         return project.manager_id == user.id

#     return False



