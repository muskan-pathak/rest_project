from django.conf import settings
from django.contrib.auth import authenticate
from django.core.mail import send_mail
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.db import transaction
from rest_framework import generics, request, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from .models import User, Profile, Client, Project, ProjectAttachment, ProjectTask, TaskComment, ProjectType, ProjectMapping, ProjectSubTask, Status, ContactInfo, UserAddress
from .serializers import (UserSerializer,ClientSerializer,LoginSerializer,SendOTPSerializer,VerifyOTPSerializer,
ForgotPasswordSerializer,ResetPasswordSerializer,ProjectSerializer,ProjectAttachmentSerializer,ProfileSerializer,ProjectTaskSerializer,TaskCommentSerializer,ProjectTypeSerializer,StatusSerializer,ProjectMappingSerializer,ProjectSubTaskSerializer,)
from .utils import validate_user_otp, send_limited_otp,can_update_project,is_admin_or_super_admin,is_super_admin,is_admin,exclude_super_admin_created,get_accessible_subtasks,can_delete_project,can_update_task,has_modify_subtask_permission,has_delete_subtask_permission,apply_task_filters,clear_teamleader_assignments,has_model_permission,check_model_permission
import logging
import json
from django.utils.dateparse import parse_date
from django.db.models import ProtectedError
from django.contrib.auth.models import Permission

def get_accessible_projects(user, queryset):
    profile_name = (
        user.profile.name.strip().casefold()
        if user.profile else ""
    )
    if profile_name in ['admin', 'super admin']:
        return queryset
    # if profile_name == 'super admin': # super admin can see all projects
    #     return queryset
    # if profile_name == 'admin': # admin cannot see projects created by super admin
    #     return exclude_super_admin_created(queryset)
    if profile_name == 'client': # client can see only their projects
        return queryset.filter(client_user=user)
    if profile_name == 'manager': # manager can see project assign to them 
        return queryset.filter(manager=user)
    # if profile_name == 'teamleader':
    #     return queryset.filter(
    #         Q(created_by=user) |
    #         Q(manager=user) |
    #         Q(project_mapping__team_leaders=user)
    #     ).distinct()
    if profile_name == 'teamleader':
        return queryset.filter(
            project_mapping__team_leaders=user
        ).distinct()
    if profile_name == 'developer':
        return queryset.filter(
            project_mapping__developers=user
        ).distinct()
    return queryset.none()
   

def get_accessible_tasks(user, queryset):
    profile_name = (
        user.profile.name.strip().casefold().replace(" ", "")
        if user.profile else ""
    )
    if profile_name in ['admin', 'superadmin']:
        return queryset
    # if profile_name == 'superadmin':
    #     return queryset
    # if profile_name == 'admin':
    #     return queryset
    if profile_name == 'manager':
        return queryset.filter(
            Q(created_by=user) |
            Q(assign_to=user)
        ).distinct()

    if profile_name == 'teamleader':
        return queryset.filter(
            project__project_mapping__team_leaders=user
        ).filter(
            Q(created_by=user) |
            Q(assign_to=user)
        ).distinct()
    # if profile_name == 'teamleader':
    #     return queryset.filter(
    #         Q(created_by=user) |
    #         Q(assign_to=user)
    #     ).distinct()
    if profile_name == 'developer':
        return queryset.filter(
            assign_to=user
        ).distinct()

    return queryset.none()


class UserListCreateAPI(APIView): # this is for creating users and listing all users
    permission_classes = [IsAuthenticated] # this for allowing any user to acess this view
    def get(self, request):
        if not check_model_permission(request.user, "user", "view"):
                return Response(
        {"error": "You do not have permission to view users."},
        status=status.HTTP_403_FORBIDDEN
    )
        allowed_params = {'status','search','first_name','last_name','email','profile','phone','is_default','page'}
        invalid_params = set(request.query_params.keys()) - allowed_params
        if invalid_params:
            return Response(
                {
                    "error": "Invalid filter parameter.",
                    "invalid_params": list(invalid_params)
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        user_status = request.query_params.get('status', 'Active').strip()
        if user_status.lower() not in ['active', 'inactive']:
            return Response(
                {
                    "error": "Status must be either Active or Inactive."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        users = User.objects.filter(
            status__iexact=user_status
        )
        # user_status = request.query_params.get('status', 'Active')
        # users = User.objects.filter(
        #     # is_active=True,
        #     status__iexact=user_status
        # )

        if not is_admin_or_super_admin(request.user):
            users = users.filter(
                Q(id=request.user.id) |
                Q(created_by=request.user)
            ).distinct()

        print("LOGGED IN USER:", request.user.username)
        print("USER PROFILE:", request.user.profile.name)
        print("BEFORE SEARCH:", users.count())
        search = request.query_params.get("search", "").strip()
        if search:
            for word in search.split():
                users = users.filter(
                    Q(username__icontains=word) |
                    Q(email__icontains=word) |
                    Q(first_name__icontains=word) |
                    Q(last_name__icontains=word) |
                    Q(contactinfo__contact_type='Email',
                    contactinfo__email__icontains=word) |
                    Q(contactinfo__contact_type='Phone',
                    contactinfo__phone__icontains=word) |
                    Q(profile__name__icontains=word)
                )
            print("AFTER SEARCH:", users.count())
        first_name = request.query_params.get("first_name", "").strip()
        last_name = request.query_params.get("last_name", "").strip()
        email = request.query_params.get("email", "").strip()
        profile = request.query_params.get("profile", "").strip()
        phone = request.query_params.get("phone", "").strip()
        if first_name:
            users = users.filter(first_name__icontains=first_name)
        if last_name:
            users = users.filter(last_name__icontains=last_name)
        if email:
            users = users.filter(email__icontains=email)
        profile = request.query_params.get("profile", "").strip()
        if profile:
            if profile.isdigit():
                users = users.filter(profile_id=int(profile))
            else:
                users = users.filter(profile__name__iexact=profile)

        if phone:
            users = users.filter(
                contactinfo__contact_type='Phone',
                contactinfo__phone__icontains=phone
            )
        is_default = request.query_params.get("is_default")
        if is_default is not None:
            is_default = is_default.strip().lower()
            if is_default == "true":
                users = users.filter(profile__is_default=True)
            elif is_default == "false":
                users = users.filter(profile__is_default=False)
            else:
                return Response(
                    {
                        "error": "is_default must be either true or false."
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
        users = users.distinct()
        # Pagination
        paginator = PageNumberPagination()
        paginated_users = paginator.paginate_queryset(users, request)

        serializer = UserSerializer(
            paginated_users,
            many=True,
            context={'request': request}
        )
        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        if not check_model_permission(request.user, "user", "create"):
                return Response(
        {"error": "You do not have permission to create users."},
        status=status.HTTP_403_FORBIDDEN
    )
        # Check user create permission
        serializer = UserSerializer(
            data=request.data,
            context={'request': request}
        )

        if serializer.is_valid():
            user = serializer.save(created_by=request.user)

            try:
                send_mail(
                    subject='Welcome to Our Platform',
                    message=f'Hello {user.first_name}, your account created successfully.',
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[user.email],
                    fail_silently=False,
                )

            except Exception as e:
                print(f"Failed to send email >>>>>>> : {str(e)}")
                return Response(
                    {"error": f"User created but failed to send email: {str(e)}"},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )

            return Response(
                UserSerializer(user, context={'request': request}).data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # def post(self, request): # only admin and superadmin can create user
    #         check_model_permission(request.user, "user", "create")
    #     # if request.user.profile is None or request.user.profile.name.strip().casefold() not in ["admin", "super admin"]:
    #         return Response(
    #             {"error": "Only Admin or Super Admin can create users."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )
    #     serializer = UserSerializer(data=request.data,context={'request': request})
    #     if serializer.is_valid():
    #         user = serializer.save(created_by=request.user)
    #         try:
    #             send_mail(
    #                 subject='Welcome to Our Platform',
    #                 message=f'Hello {user.first_name}, your account created successfully.',
    #                 from_email=settings.DEFAULT_FROM_EMAIL,
    #                 recipient_list=[user.email],
    #                 fail_silently=False,
    #             )

    #         except Exception as e:
    #             print(f"Failed to send email >>>>>>> : {str(e)}")
    #             return Response(
    #                 {"error": f"User created but failed to send email: {str(e)}"},
    #                 status=status.HTTP_500_INTERNAL_SERVER_ERROR
    #             )
    #         return Response(
    #             UserSerializer(user,context={'request': request}).data,
    #             status=status.HTTP_201_CREATED
    #         )
    #     return Response(
    #         serializer.errors,
    #         status=status.HTTP_400_BAD_REQUEST
    #     )
class UserDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_user(self, pk, request):
        user_status = request.query_params.get('status', 'Active').strip()
        if user_status.lower() not in ['active', 'inactive']:
            return None
        users = User.objects.filter(
            pk=pk,
            status__iexact=user_status
        )
        if not is_admin_or_super_admin(request.user):
            users = users.filter(id=request.user.id)
        return users.first()
  
    # def check_admin_permission(self, request):
    #     if (
    #         request.user.profile is None
    #         or request.user.profile.name.strip().casefold()
    #         not in ['admin', 'super admin']
    #     ):
    #         return Response(
    #             {
    #                 "error": "Only Admin and Super Admin can get update or delete users."
    #             },
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     return None

    
    # @transaction.atomic
    # def delete_contact_records(self, request, user):
    #     contactinfo_ids = request.data.get('contactinfo_ids', [])
    #     address_ids = request.data.get('address_ids', [])

    #     # IDs must be sent as lists
    #     if not isinstance(contactinfo_ids, list):
    #         return Response(
    #             {"error": "contactinfo_ids must be a list."},
    #             status=status.HTTP_400_BAD_REQUEST
    #         )

    #     if not isinstance(address_ids, list):
    #         return Response(
    #             {"error": "address_ids must be a list."},
    #             status=status.HTTP_400_BAD_REQUEST
    #         )

    #     is_admin_user = is_admin_or_super_admin(request.user)

    #     deleted_contactinfo = []
    #     deleted_addresses = []
    #     errors = []

    #     # DELETE CONTACTINFO
    #     contactinfo_ids = list(dict.fromkeys(contactinfo_ids))

    #     for contactinfo_id in contactinfo_ids:
    #         if isinstance(contactinfo_id, bool) or not isinstance(contactinfo_id, int):
    #             errors.append({
    #                 "id": contactinfo_id,
    #                 "error": "Invalid contactinfo ID."
    #             })

    #     valid_contactinfo_ids = [
    #         contactinfo_id
    #         for contactinfo_id in contactinfo_ids
    #         if isinstance(contactinfo_id, int)
    #         and not isinstance(contactinfo_id, bool)
    #     ]

    #     contactinfo_records = list(
    #         ContactInfo.objects.select_for_update().filter(
    #             user=user,
    #             id__in=valid_contactinfo_ids
    #         ).order_by('id')
    #     )

    #     found_contactinfo_ids = {
    #         contactinfo.id for contactinfo in contactinfo_records
    #     }

    #     for contactinfo_id in valid_contactinfo_ids:
    #         if contactinfo_id not in found_contactinfo_ids:
    #             errors.append({
    #                 "id": contactinfo_id,
    #                 "error":f"ContactInfo ID {contactinfo_id} does not exist."
    #             })

    #     # Primary email deletion only by Admin/Super Admin
    #     allowed_contactinfo = []

    #     for contactinfo in contactinfo_records:
    #         if (
    #             contactinfo.contact_type == 'Email'
    #             and contactinfo.is_primary
    #             and not is_admin_user
    #         ):
    #             errors.append({
    #                 "id": contactinfo.id,
    #                 "error": "Only Admin and Super Admin can delete primary email."
    #             })
    #         else:
    #             allowed_contactinfo.append(contactinfo)

    #     # Group records by contact type
    #     contact_types = set(
    #         record.contact_type
    #         for record in allowed_contactinfo
    #     )

    #     for contact_type in contact_types:

    #         records_to_delete = [
    #             record for record in allowed_contactinfo
    #             if record.contact_type == contact_type
    #         ]

    #         ids_to_delete = {
    #             record.id for record in records_to_delete
    #         }

    #         all_records = list(
    #             ContactInfo.objects.select_for_update().filter(
    #                 user=user,
    #                 contact_type=contact_type
    #             ).order_by('id')
    #         )

    #         remaining_records = [
    #             record for record in all_records
    #             if record.id not in ids_to_delete
    #         ]

    #         # At least one Email/Phone must remain
    #         if not remaining_records:
    #             for record in records_to_delete:
    #                 errors.append({
    #                     "id": record.id,
    #                     "error": (
    #                         f"At least one {contact_type} "
    #                         "must remain."
    #                     )
    #                 })
    #             continue

    #         primary_record = next(
    #             (
    #                 record for record in records_to_delete
    #                 if record.is_primary
    #             ),
    #             None
    #         )
    #         if primary_record:
    #             primary_record.is_primary = False
    #             primary_record.save(update_fields=['is_primary'])
    #             # Promote next available record
    #             next_primary = remaining_records[0]
    #             next_primary.is_primary = True
    #             next_primary.modified_by = request.user
    #             next_primary.save()
    #             if contact_type == 'Email':
    #                 user.email = next_primary.email
    #                 user.modified_by = request.user
    #                 user.save(
    #                     update_fields=[
    #                         'email',
    #                         'modified_by',
    #                         'modified_at'
    #                     ]
    #                 )

    #             elif contact_type == 'Phone':
    #                 user.phone = next_primary.phone
    #                 user.modified_by = request.user
    #                 user.save(
    #                     update_fields=[
    #                         'phone',
    #                         'modified_by',
    #                         'modified_at'
    #                     ]
    #                 )

    #         for record in records_to_delete:
    #             deleted_contactinfo.append(record.id)
    #             record.delete()
                

    #     # DELETE ADDRESSES
    #     address_ids = list(dict.fromkeys(address_ids))
    #     for address_id in address_ids:
    #         if isinstance(address_id, bool) or not isinstance(address_id, int):
    #             errors.append({
    #                 "id": address_id,
    #                 "error": "Invalid address ID."
    #             })

    #     valid_address_ids = [
    #         address_id
    #         for address_id in address_ids
    #         if isinstance(address_id, int)
    #         and not isinstance(address_id, bool)
    #     ]

    #     address_records = list(
    #         UserAddress.objects.select_for_update().filter(
    #             user=user,
    #             id__in=valid_address_ids
    #         ).order_by('id')
    #     )

    #     found_address_ids = {
    #         address.id for address in address_records
    #     }

    #     for address_id in valid_address_ids:
    #         if address_id not in found_address_ids:
    #             errors.append({
    #                 "id": address_id,
    #                 "error":f"Address ID {address_id} does not exist."
    #             })

    #     ids_to_delete = {
    #         address.id for address in address_records
    #     }

    #     remaining_addresses = list(
    #         UserAddress.objects.select_for_update().filter(
    #             user=user
    #         ).exclude(
    #             id__in=ids_to_delete
    #         ).order_by('id')
    #     )

    #     # At least one address must remain
    #     if address_records and not remaining_addresses:
    #         for address in address_records:
    #             errors.append({
    #                 "id": address.id,
    #                 "error": "At least one address must remain."
    #             })

    #         address_records = []

        
    #     # Promote next address if primary is being deleted
    #     if address_records:
    #         primary_address = next(
    #             (
    #                 address for address in address_records
    #                 if address.is_primary
    #             ),
    #             None
    #         )

    #         if primary_address:
    #             # First demote old primary address
    #             primary_address.is_primary = False
    #             primary_address.modified_by = request.user
    #             primary_address.save(
    #                 update_fields=['is_primary','modified_by','modified_at'])
    #             # Then promote next address
    #             next_primary = remaining_addresses[0]
    #             next_primary.is_primary = True
    #             next_primary.modified_by = request.user
    #             next_primary.save()
    #         # Delete selected addresses
    #         for address in address_records:
    #             deleted_addresses.append(address.id)
    #             address.delete()
    #     messages = []
    #     if deleted_contactinfo:
    #         ids = ", ".join(map(str, deleted_contactinfo))
    #         messages.append(
    #             f"ContactInfo ID {ids} deleted successfully."
    #         )

    #     if deleted_addresses:
    #         ids = ", ".join(map(str, deleted_addresses))
    #         messages.append(
    #             f"Address ID {ids} deleted successfully."
    #         )

    #     if errors and not messages:
    #         return Response(
    #             {"message": errors[0]["error"]},
    #             status=status.HTTP_400_BAD_REQUEST
    #         )

    #     return Response(
    #         {"message": " ".join(messages)},
    #         status=status.HTTP_200_OK
    #     )

    # def delete(self, request, pk):
    #     user = self.get_user(pk, request)
    #     if not user:
    #         return Response(
    #             {"error": "User not found."},
    #             status=status.HTTP_404_NOT_FOUND
    #         )
    #     if (
    #         'contactinfo_ids' not in request.data
    #         and 'address_ids' not in request.data
    #     ):
    #         return Response(
    #             {
    #                 "error": "Please provide contactinfo_ids or address_ids."
    #             },
    #             status=status.HTTP_400_BAD_REQUEST
    #         )

    #     return self.delete_contact_records(request, user)
               
    def get(self, request, pk):
        if not check_model_permission(request.user, "user", "view"):
                return Response(
        {"error": "You do not have permission to view users."},
        status=status.HTTP_403_FORBIDDEN
    )
        user_status = request.query_params.get('status', 'Active').strip()
        if user_status.lower() not in ['active', 'inactive']:
            return Response(
                {"error": "Status must be either Active or Inactive."},
                status=status.HTTP_400_BAD_REQUEST
            )
        user = self.get_user(pk, request)
        if not user:
            return Response(
                {"error": "User not found."},
                status=status.HTTP_404_NOT_FOUND
            )
        serializer = UserSerializer(
            user,
            context={'request': request}
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

    def put(self, request, pk):
        if not check_model_permission(request.user, "user", "update"):
             return Response(
        {"error": "You do not have permission to update users."},
        status=status.HTTP_403_FORBIDDEN
    )
        user = self.get_user(pk, request)
        if user is None:
            return Response(
                {"error": "User not found"},
                status=status.HTTP_404_NOT_FOUND
            )
        is_admin = is_admin_or_super_admin(request.user)
        restricted_fields = ['profile', 'email', 'username', 'status']
        if not is_admin and any(
            field in request.data for field in restricted_fields
        ):
            return Response(
                {"error": "You cannot update profile, email, username or status."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = UserSerializer(user, data=request.data,context={'request': request})
        if serializer.is_valid():
            serializer.save(modified_by=request.user)
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
     
    def patch(self, request, pk):
        action = request.data.get('action')
        if action == 'delete':
            if not check_model_permission(
                request.user, "user", "delete"
            ):
                return Response(
                    {"error": "You do not have permission to delete users."},
                    status=status.HTTP_403_FORBIDDEN
                )
        else:
            if not check_model_permission(
                request.user, "user", "update"
            ):
                return Response(
                    {"error": "You do not have permission to update users."},
                    status=status.HTTP_403_FORBIDDEN
                )
        # if action == 'delete':
        #     check_model_permission(request.user, "user", "delete")
        # else:
        #     check_model_permission(request.user, "user", "update")
        user = self.get_user(pk, request)
        if user is None:
            return Response(
                {"error": "User not found"},
                status=status.HTTP_404_NOT_FOUND
            )
        is_admin_user = is_admin_or_super_admin(request.user)
        # DELETE USER
        action = request.data.get('action')
        if action == 'delete':
            # DELETE CONTACTINFO AND ADDRESSES
            # if (
            #     'contactinfo_ids' in request.data
            #     or 'address_ids' in request.data
            # ):
            #     return self.delete_contact_records(request, user)

            # DELETE USER
            if not is_admin_or_super_admin(request.user):
                return Response(
                    {"error": "Only Admin and Super Admin can delete users."},
                    status=status.HTTP_403_FORBIDDEN
                )

            if (
                is_admin_or_super_admin(request.user)
                and user.created_by
                and is_super_admin(user.created_by)
                and not is_super_admin(request.user)
            ):
                return Response(
                    {"error": "Admin cannot delete Super Admin created user."},
                    status=status.HTTP_403_FORBIDDEN
                )

            # user.is_active = False
            user.status = 'Inactive'
            user.modified_by = request.user
            user.save(update_fields=['status','modified_by', 'modified_at'])

            return Response(
                {"message": "User deleted successfully."},
                status=status.HTTP_200_OK
            )
        # NORMAL UPDATE
        restricted_fields = ['profile', 'email', 'username', 'status']
        if not is_admin_user and any(
            field in request.data for field in restricted_fields
        ):
            return Response(
                {"error": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = UserSerializer( user,data=request.data,
            partial=True,context={'request': request})
        if serializer.is_valid():
            serializer.save(modified_by=request.user)
            return Response(
                serializer.data,
                status=status.HTTP_200_OK
            )
        return Response(
            serializer.errors,status=status.HTTP_400_BAD_REQUEST)      

class LoginAPIView(APIView):
    def post(self, request):
        serializer = LoginSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST, 
            )

        email = serializer.validated_data["email"]
        password = serializer.validated_data["password"]

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return Response(
                {"error": "Invalid email"},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if user.status != "Active":
            return Response(
                {"error": "Your account is inactive"},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.check_password(password):
            return Response(
                {"error": "Invalid password"},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        # authenticated_user = authenticate(
        # request,
        # username=user.username,
        # password=password,)

        # if authenticated_user is None:
        #     return Response(
        #         {"error": "Invalid password"},
        #         status=status.HTTP_401_UNAUTHORIZED,
        #     )

        # user = authenticated_user
        refresh = RefreshToken.for_user(user)
        return Response(
    {"message": "Login successful",
        "user": {
            "id": user.id,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "profile": {
                "id": user.profile.id,
                "name": user.profile.name,
                "is_default": user.profile.is_default
            } if user.profile else None
        },
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    },
    status=status.HTTP_200_OK,
)
       

class SendOTPAPIView(APIView):
    def post(self, request):
        serializer = SendOTPSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        email = serializer.validated_data["email"]

        try:
            user = User.objects.get(
                email=email,
                status="Active"
            )
        except User.DoesNotExist:
            return Response(
                {"error": "No active user found with this email"},
                status=status.HTTP_404_NOT_FOUND
            )

        send_limited_otp(user,"Your OTP Code","Your OTP is ")
        return Response(
            {"message": "OTP sent successfully to your email"},
            status=status.HTTP_200_OK
        )
    
class VerifyOTPAPIView(APIView):
    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = serializer.validated_data["email"]
        otp = serializer.validated_data["otp"]

        try:
            user = User.objects.get(email=email, status="Active")
        except User.DoesNotExist:
            return Response(
                {"error": "Invalid email or OTP"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not validate_user_otp(user, otp):
            return Response(
                {"error": "Invalid or expired OTP"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.otp_hash = None
        user.otp_created_at = None
        user.otp_expires_at = None

        user.save(update_fields=[
            "otp_hash",
            "otp_created_at",
            "otp_expires_at"
        ])

        # user.otp_is_used = True 
        # user.save(update_fields=["otp_is_used"]) 

        return Response(
            {"message": "OTP verified successfully"},
            status=status.HTTP_200_OK,
        )

class ForgotPasswordAPIView(APIView):
    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        email = serializer.validated_data["email"]

        try:
            user = User.objects.get(
                email=email,
                status="Active"
            )
        except User.DoesNotExist:
            return Response(
                {"error": "No active user found with this email"},
                status=status.HTTP_404_NOT_FOUND
            )

        send_limited_otp(
            user,"Password Reset OTP","Your password reset OTP is ")
     
        return Response(
            {"message": "Password reset OTP sent successfully"},
            status=status.HTTP_200_OK
        )


class ResetPasswordAPIView(APIView):
    def post(self, request):
        serializer = ResetPasswordSerializer(data=request.data)

        if not serializer.is_valid():
            return Response(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = serializer.validated_data["email"]
        otp = serializer.validated_data["otp"]
        new_password = serializer.validated_data["new_password"]

        try:
            user = User.objects.get(email=email, status="Active")
        except User.DoesNotExist:
            return Response(
                {"error": "Invalid email or OTP"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not validate_user_otp(user, otp):
            return Response(
                {"error": "Invalid or expired OTP"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(new_password)
        user.otp_hash = None
        user.otp_created_at = None
        user.otp_expires_at = None
        user.save(update_fields=["password","otp_hash","otp_created_at","otp_expires_at"])

        return Response(
            {"message": "Password reset successfully"},
            status=status.HTTP_200_OK,
        )

# class MePermissionsAPIView(APIView):
#     permission_classes = [IsAuthenticated]
#     def get(self, request):
#         profile = getattr(request.user, 'profile', None)
#         # User has no assigned profile
#         if not profile:
#             return Response(
#                 {
#                     "profile": None,
#                     "permissions": []
#                 },
#                 status=status.HTTP_200_OK
#             )
#         return Response(
#             {
#                 "profile": {
#                     "id": profile.id,
#                     "name": profile.name
#                 },
#                 "permissions": profile.permissions or []
#             },
#             status=status.HTTP_200_OK
#         )



class ClientListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request): # to get the list of clients
        if not check_model_permission(request.user, "client", "view"):
            return Response(
        {"error": "You do not have permission to view clients."},
        status=status.HTTP_403_FORBIDDEN
    )
        client_status = request.query_params.get('status', 'Active')
        if is_admin_or_super_admin(request.user):
            clients = Client.objects.filter(
                status__iexact=client_status
            )
        else:
            clients = Client.objects.filter(
                status__iexact=client_status,
                created_by=request.user
            )
        # clients = Client.objects.filter(status__iexact=client_status) 
        search = request.query_params.get("search", "").strip() # general search

        if search:
            for word in search.split():
                clients = clients.filter(
                    Q(first_name__icontains=word) |
                    Q(last_name__icontains=word) |
                    Q(email__icontains=word) |
                    Q(contact_number__icontains=word) |
                    Q(country__icontains=word) |
                    Q(address__icontains=word)
                )

        # Individual Filters
        first_name = request.query_params.get("first_name", "").strip()
        last_name = request.query_params.get("last_name", "").strip()
        email = request.query_params.get("email", "").strip()
        contact_number = request.query_params.get("contact_number", "").strip()
        country = request.query_params.get("country", "").strip()
        address = request.query_params.get("address", "").strip()

        if first_name:
            clients = clients.filter(first_name__icontains=first_name)

        if last_name:
            clients = clients.filter(last_name__icontains=last_name)

        if email:
            clients = clients.filter(email__icontains=email)

        if contact_number:
            clients = clients.filter(contact_number__exact=contact_number)

        if country:
            clients = clients.filter(country__iexact=country)

        if address:
            clients = clients.filter(address__icontains=address)

        # Pagination
        paginator = PageNumberPagination()
        paginated_clients = paginator.paginate_queryset(clients, request)
        serializer = ClientSerializer(paginated_clients, many=True)
        return paginator.get_paginated_response(serializer.data)
        
       

    def post(self, request): 
        if not check_model_permission(request.user, "client", "create"):
                return Response(
        {"error": "You do not have permission to create clients."},
        status=status.HTTP_403_FORBIDDEN
    )
        serializer = ClientSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save(
                created_by=request.user,
                modified_by=request.user
            )
            return Response(
                serializer.data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )


class ClientDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_client(self, pk, request):
        clients = Client.objects.filter(
            pk=pk,
            status='Active'
        )
        if not is_admin_or_super_admin(request.user):
            clients = clients.filter(created_by=request.user)
        return clients.first()

    def get(self, request, pk):
        if not check_model_permission(request.user, "client", "view"):
                return Response(
        {"error": "You do not have permission to view clients."},
        status=status.HTTP_403_FORBIDDEN
    )
        client = self.get_client(pk,request) # calling helper method to get active client
        if client is None: # check krta h helper method ko clent mila ya nhi
            return Response(
                {"error": "Client not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ClientSerializer(client)
        return Response(serializer.data, status=status.HTTP_200_OK)

    
    def put(self, request, pk):
        if not check_model_permission(request.user, "client", "update"):
            return Response(
        {"error": "You do not have permission to update clients."},
        status=status.HTTP_403_FORBIDDEN
    )
        client = self.get_client(pk,request)
        if client is None:
            return Response(
                {"error": "Client not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ClientSerializer(client, data=request.data)

        if serializer.is_valid():
            serializer.save(modified_by=request.user)
            return Response(serializer.data, status=status.HTTP_200_OK)

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    def patch(self, request, pk):
        if not request.data:
            if not check_model_permission(request.user, "client", "delete"):
                return Response(
                    {"error": "You do not have permission to delete clients."},
                    status=status.HTTP_403_FORBIDDEN
                )
        else:
            if not check_model_permission(request.user, "client", "update"):
                return Response(
                    {"error": "You do not have permission to update clients."},
                    status=status.HTTP_403_FORBIDDEN
                )
        client = self.get_client(pk,request)
        if client is None:
            return Response(
                {"error": "Client not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        # Check permission
        # if not request.data:
        #     check_model_permission(request.user, "client", "delete")
        # else:
        #     check_model_permission(request.user, "client", "update")

        if not request.data: # soft delete 
            client.status = 'Inactive'
            client.modified_by = request.user

            client.save(
                update_fields=['status','modified_by','modified_at'])
            
            return Response(
                {"message": "Client deleted successfully"},
                status=status.HTTP_200_OK
            )

        # Normal Partial Update
        serializer = ClientSerializer(client,data=request.data,partial=True)      
        if serializer.is_valid():
            serializer.save(modified_by=request.user)

            return Response(
                serializer.data,status=status.HTTP_200_OK)    

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

def send_project_notification(project):
    client = project.client

    if not client or not client.email:
        return False

    manager = project.manager

    if manager:
        manager_name = (
            f"{manager.first_name} {manager.last_name}"
        ).strip()

        manager_name = manager_name or manager.email or "Not available"
        manager_email = manager.email or "Not available"
    else:
        manager_name = "Not assigned"
        manager_email = "Not assigned"

    subject = f"New Project Assigned: {project.project_title}"

    message = f"""
Hello {client.first_name + ' ' + client.last_name if client.first_name and client.last_name else 'Client'},

A new project has been created as per your requirements.

Project Details:

Project Title: {project.project_title}
Project Status: {project.project_status}
Description: {project.description or 'Not provided'}

Assigned Manager:
Name: {manager_name}
Email: {manager_email}

Regards,
Project Management Team
"""

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[client.email],
            fail_silently=False
        )
        return True

    except Exception:
        logging.getLogger(__name__).exception(
            "Project notification email could not be sent."
        )
        return False

def send_manager_notification(project):
    manager = project.manager

    if not manager or not manager.email:
        return False

    client = project.client

    if client:
        client_name = (
            f"{client.first_name} {client.last_name}"
        ).strip()

        client_name = client_name or "Not available"
        client_email = client.email or "Not available"
    else:
        client_name = "Not assigned"
        client_email = "Not available"

    subject = f"New Project Assigned: {project.project_title}"

    message = f"""
Hello {manager.first_name or 'Manager'},

A new project has been assigned to you.

Project Details:

Project Title: {project.project_title}
Project Status: {project.project_status}
Description: {project.description or 'Not provided'}

Associated Client:
Name: {client_name}
Email: {client_email}

Regards,
Project Management Team
"""

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[manager.email],
            fail_silently=False
        )
        return True

    except Exception:
        logging.getLogger(__name__).exception(
            "Manager notification email could not be sent."
        )
        return False


class ProjectListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    # def get_queryset(self):
    #     return (
    #         Project.objects
    #         .filter(is_deleted=False)
    #         .exclude(project_status='Inactive')
    #         .prefetch_related('attachments')
    #         .order_by('-id')
    #     )
    def get_queryset(self):
        return (
            Project.objects
            .filter(is_deleted=False)
            # .exclude(project_status__name__iexact='Inactive')
            .select_related('client','client_user','client_user__profile','manager','manager__profile')      
            .prefetch_related('attachments')
            .order_by('-id')
        )

    def get(self, request):
        if not check_model_permission(request.user, "project", "view"):
                return Response(
        {"error": "You do not have permission to view projects."},
        status=status.HTTP_403_FORBIDDEN
    )
        project_status_filter = request.query_params.get('status', '').strip()
        is_deleted = request.query_params.get(
            'is_deleted', 'false'
        ).strip().lower()
        if is_deleted == 'true':
            projects = Project.objects.filter(
                is_deleted=True
            ).prefetch_related('attachments').order_by('-id')
        elif is_deleted == 'false':
            projects = self.get_queryset()
        else:
            return Response({
                'error': 'is_deleted must be true or false.'
            }, status=status.HTTP_400_BAD_REQUEST)

        if project_status_filter:
            projects = projects.filter(
                project_status__name__iexact=project_status_filter)
    
        projects = get_accessible_projects(
            request.user,
            projects
        )

        profile_name = (
            request.user.profile.name.strip().casefold()
            if request.user.profile else ""
        )
        # Check whether Client has any project assigned
        if profile_name == 'client':
            has_projects = Project.objects.filter(
                client_user=request.user,
                is_deleted=False
            ).exists()

            if not has_projects:
                return Response(
                    {
                        'error': "You don't have permission to access projects."
                    },
                    status=status.HTTP_403_FORBIDDEN
                ) 
        search = request.query_params.get("search", "").strip()
        if search:
            for word in search.split():
                projects = projects.filter(
                    Q(project_title__icontains=word) |
                    Q(project_type__name__icontains=word) |
                    Q(description__icontains=word) |
                    Q(client__first_name__icontains=word) |
                    Q(client__last_name__icontains=word) |
                    Q(client__email__icontains=word) |
                    Q(client_user__first_name__icontains=word) |
                    Q(client_user__last_name__icontains=word) |
                    Q(client_user__email__icontains=word) |
                    Q(client_user__phone__icontains=word) |
                    Q(manager__first_name__icontains=word) |
                    Q(manager__last_name__icontains=word) |
                    Q(project_status__name__icontains=word) |
                    Q(manager__email__icontains=word)

                )

        # Individual filters
        project_title = request.query_params.get("project_title", "").strip()
        project_type = request.query_params.get("project_type", "").strip()
        description = request.query_params.get("description", "").strip()
        project_status = request.query_params.get("project_status", "").strip()
        client = request.query_params.get("client", "").strip()
        manager = request.query_params.get("manager", "").strip()

        if project_title:
            projects = projects.filter(project_title__icontains=project_title)

        if project_type:
            projects = projects.filter(project_type__name__icontains=project_type)

        if description:
            projects = projects.filter(description__icontains=description)

        # if project_status:
        #     projects = projects.filter(project_status__iexact=project_status)
        if project_status:
            projects = projects.filter(
                project_status__name__iexact=project_status
            )
        if client.isdigit():
            projects = projects.filter(client_id=int(client))

        client_first_name = request.query_params.get("client_first_name")
        client_last_name = request.query_params.get("client_last_name")
        client_username = request.query_params.get("client_username")
        client_email = request.query_params.get("client_email")
        client_user = request.query_params.get('client_user', '').strip()
        client_user_first_name = request.query_params.get('client_user_first_name', '').strip()
        client_user_last_name = request.query_params.get('client_user_last_name', '').strip()
        client_user_email = request.query_params.get('client_user_email', '').strip()
        client_user_phone = request.query_params.get('client_user_phone', '').strip()


        if client_first_name:
            projects = projects.filter(client__first_name__icontains=client_first_name)


        if client_last_name:
            projects = projects.filter(client__last_name__icontains=client_last_name)


        # if client_username:
        #     projects = projects.filter(client__username__icontains=client_username)
        if client_username:
            projects = projects.filter(
                client_user__username__icontains=client_username
            )

        if client_email:
            projects = projects.filter(client__email__icontains=client_email)

        if client_user.isdigit():
            projects = projects.filter(client_user_id=int(client_user))

        if client_user_first_name:
            projects = projects.filter(
                client_user__first_name__icontains=client_user_first_name
            )

        if client_user_last_name:
            projects = projects.filter(
                client_user__last_name__icontains=client_user_last_name
            )

        if client_user_email:
            projects = projects.filter(
                client_user__email__icontains=client_user_email
            )

        if client_user_phone:
            projects = projects.filter(
                client_user__phone__icontains=client_user_phone
            )
        if manager.isdigit():
            projects = projects.filter(manager_id=int(manager))
        manager_first_name = request.query_params.get("manager_first_name")
        manager_last_name = request.query_params.get("manager_last_name")
        manager_username = request.query_params.get("manager_username")
        manager_email = request.query_params.get("manager_email")
        if manager_first_name:
            projects = projects.filter(manager__first_name__icontains=manager_first_name)
        if manager_last_name:
            projects = projects.filter(manager__last_name__icontains=manager_last_name)
        if manager_username:
            projects = projects.filter(manager__username__icontains=manager_username)
        if manager_email:
            projects = projects.filter(manager__email__icontains=manager_email)

        paginator = PageNumberPagination()
        paginated_projects = paginator.paginate_queryset(projects, request)
        serializer = ProjectSerializer(
            paginated_projects,
            many=True,
            context={'request': request}
        )
        return paginator.get_paginated_response(serializer.data)

    
    @transaction.atomic
    def post(self, request):
        if not check_model_permission(request.user, "project", "create"):
            return Response(
        {"error": "You do not have permission to create projects."},
        status=status.HTTP_403_FORBIDDEN
    )

        # Only Admin and Super Admin can create projects
        # allowed_profiles = ['Admin', 'Super Admin']
        # user_profile = request.user.profile.name
        # if user_profile not in allowed_profiles:
        #     return Response(
        #         {'error': 'You do not have permission to do this.'},
        #         status=status.HTTP_403_FORBIDDEN
        #     )
        serializer = ProjectSerializer(
            data=request.data,
            context={'request': request}
        )
        if serializer.is_valid():
            project = serializer.save()
            transaction.on_commit(
                lambda: send_project_notification(project)
            )
            transaction.on_commit(
                lambda: send_manager_notification(project)
            )
            response_serializer = ProjectSerializer(
                project,
                context={'request': request}
            )
            return Response(
                response_serializer.data,
                status=status.HTTP_201_CREATED
            )
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
class ProjectDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    def get_queryset(self):
        return (
            Project.objects
            .filter(is_deleted=False)
            # .exclude(project_status__name__iexact='Inactive')
            # .exclude(project_status='Inactive')
            .prefetch_related('attachments')
        )
    def get_project(self, pk, request):
        try:
            projects = get_accessible_projects(
                request.user,
                self.get_queryset()
            )
            return projects.get(pk=pk)
        except Project.DoesNotExist:
            return None

    def get(self, request, pk):
        if not check_model_permission(request.user, "project", "view"):
            return Response(
        {"error": "You do not have permission to view projects."},
        status=status.HTTP_403_FORBIDDEN
    )
        project = self.get_project(pk,request)
        if project is None:
            return Response(
                {'error': 'Project not found.'},
                status=status.HTTP_404_NOT_FOUND
            )
        serializer = ProjectSerializer(
            project,
            context={'request': request}
        )
        return Response(serializer.data)

    @transaction.atomic
    def put(self, request, pk):
        if not check_model_permission(request.user, "project", "update"):
            return Response(
        {"error": "You do not have permission to update projects."},
        status=status.HTTP_403_FORBIDDEN
    )
        project = self.get_project(pk,request)
        if project is None:
            return Response(
                {'error': 'Project not found.'},
                status=status.HTTP_404_NOT_FOUND
            )
         # Check project update permission
        if not can_update_project(request.user,project,request.data):
            return Response(
                {'error': 'You do not have permission to update this project.'},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = ProjectSerializer(
            project,
            data=request.data,
            context={'request': request}
        )
        if serializer.is_valid():
            project = serializer.save()
            response_serializer = ProjectSerializer(
                project,
                context={'request': request}
            )
            return Response(response_serializer.data)
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        ) 

    @transaction.atomic
    def patch(self, request, pk):
        # Model-level permission check
        # if request.data.get('action') == 'delete':
        #     check_model_permission(request.user, "project", "delete")
        # else:
        #     check_model_permission(request.user, "project", "update")
        # Project soft delete
        if request.data.get('action') == 'delete':
            if not check_model_permission(
                request.user, "project", "delete"
            ):
                return Response(
                    {"error": "You do not have permission to delete projects."},
                    status=status.HTTP_403_FORBIDDEN
                )
        else:
            if not check_model_permission(
                request.user, "project", "update"
            ):
                return Response(
                    {"error": "You do not have permission to update projects."},
                    status=status.HTTP_403_FORBIDDEN
                )
            if not is_admin_or_super_admin(request.user):
                return Response(
                    {'error': 'You do not have permission to delete this project.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            project = self.get_project(pk, request)
            if project is None:
                return Response(
                    {'error': 'Project not found.'},
                    status=status.HTTP_404_NOT_FOUND
                )
            if not can_delete_project(request.user, project):
                return Response(
                    {'error': 'You do not have permission to delete this project.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            project.is_deleted = True
            project.deleted_at = timezone.now()
            project.modified_by = request.user
            project.save(
                update_fields=[
                    'is_deleted',
                    'modified_by',
                    'modified_at'
                ]
            )

            return Response(
                {'message': 'Project deleted successfully.'},
                status=status.HTTP_200_OK
            )

        # partial update
        project = self.get_queryset().filter(pk=pk).first()
        if project is None:
            return Response(
                {'error': 'Project not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        if not can_update_project(request.user, project, request.data):
            return Response(
                {'error': 'You do not have permission to update this project.'},
                status=status.HTTP_403_FORBIDDEN
            )
        # project = self.get_project(pk, request)
        # if project is None:
        #     return Response(
        #         {'error': 'Project not found.'},
        #         status=status.HTTP_404_NOT_FOUND
        #     )

        if not can_update_project(request.user, project, request.data):
            return Response(
                {'error': 'You do not have permission to update this project.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = ProjectSerializer(
            project,
            data=request.data,
            partial=True,
            context={'request': request}
        )

        if serializer.is_valid():
            project = serializer.save()

            response_serializer = ProjectSerializer(
                project,
                context={'request': request}
            )

            return Response(response_serializer.data)

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        ) 

    @transaction.atomic
    def delete(self, request, pk):
        if not check_model_permission(request.user, "project", "delete"):
            return Response(
                {"error": "You do not have permission to delete projects or their attachments."},
                status=status.HTTP_403_FORBIDDEN
            )
        # if 'attachment_ids_delete' in request.data:
        #     check_model_permission(
        #         request.user, "project_attachment", "delete"
        #     )
        # else:
        #     check_model_permission(
        #         request.user, "project", "delete"
        #     )

        project = self.get_project(pk,request)
        if project is None:
            return Response(
                {'error': 'Project not found.'},
                status=status.HTTP_404_NOT_FOUND
            )
        # Attachment hard delete using attachment IDs
        if 'attachment_ids_delete' in request.data:
            raw_ids = request.data.get('attachment_ids_delete')
            # Handle FormData repeated keys
            if hasattr(request.data, 'getlist'):
                values = request.data.getlist('attachment_ids_delete')

                if len(values) > 1:
                    raw_ids = values
                elif values:
                    raw_ids = values[0]

            # Handle JSON string in FormData
            if isinstance(raw_ids, str):
                try:
                    raw_ids = json.loads(raw_ids)
                except (ValueError, TypeError):
                    raw_ids = [raw_ids]

            # IDs must be a list
            if not isinstance(raw_ids, list) or not raw_ids:
                return Response(
                    {
                        'error': {
                            'attachment_ids_delete':
                            'Please provide a non-empty list of attachment IDs.'
                        }
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate IDs
            try:
                attachment_ids = [int(item) for item in raw_ids]
            except (ValueError, TypeError):
                return Response(
                    {
                        'error': {
                            'attachment_ids_delete':
                            'Attachment IDs must be valid integers.'
                        }
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if any(item <= 0 for item in attachment_ids):
                return Response(
                    {
                        'error': {
                            'attachment_ids_delete':
                            'Attachment IDs must be positive integers.'
                        }
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Remove duplicate IDs
            attachment_ids = list(set(attachment_ids))

            # Get attachments belonging to this project only
            attachments = project.attachments.filter(
                id__in=attachment_ids
            )

            found_ids = set(
                attachments.values_list('id', flat=True)
            )

            requested_ids = set(attachment_ids)

            if found_ids != requested_ids:
                return Response(
                    {
                        'error': {
                            'attachment_ids_delete':
                            'One or more attachment IDs do not belong to this project.'
                        }
                    },
                    status=status.HTTP_404_NOT_FOUND
                )

            # Hard delete
            for attachment in attachments:
                attachment.delete()

            return Response(
                {
                    'message': 'Attachments deleted successfully.',
                    'deleted_ids': attachment_ids
                },
                status=status.HTTP_200_OK
            )

        # Project soft delete (existing behavior)
        project.is_deleted = True
        project.deleted_at = timezone.now()
        project.modified_by = request.user

        project.save(
            update_fields=[
                'is_deleted',
                'deleted_at',
                'modified_by',
                'modified_at'
            ]
        )

        return Response(
            {'message': 'Project deleted successfully.'},
            status=status.HTTP_200_OK
        )
  
    # def delete(self, request, pk, attachment_id=None):
    # # Individual attachment hard delete
    #     if attachment_id is not None:
    #         if not can_delete_project(request.user, project):
    #             return Response(
    #                 {'error': 'You do not have permission to delete this attachment.'},
    #                 status=status.HTTP_403_FORBIDDEN
    #             )
    #         project = self.get_project(pk, request)
    #         if project is None:
    #             return Response(
    #                 {'error': 'Project not found.'},
    #                 status=status.HTTP_404_NOT_FOUND
    #             )

    #         try:
    #             attachment = project.attachments.get(id=attachment_id)
    #         except ProjectAttachment.DoesNotExist:
    #             return Response(
    #                 {'error': 'Attachment not found in this project.'},
    #                 status=status.HTTP_404_NOT_FOUND
    #             )
    #         attachment.delete()
    #         return Response(
    #             {'message': 'Attachment deleted successfully.'},
    #             status=status.HTTP_200_OK
    #         )
    #     # Project soft delete
    #     project = self.get_project(pk)
    #     if project is None:
    #         return Response(
    #             {'error': 'Project not found.'},
    #             status=status.HTTP_404_NOT_FOUND
    #         )
    #     project.is_deleted = True
    #     project.deleted_at = timezone.now()
    #     project.modified_by = request.user
    #     project.save(
    #         update_fields=['is_deleted','deleted_at','modified_by','modified_at'])
    
    #     return Response(
    #         {'message': 'Project deleted successfully.'},
    #         status=status.HTTP_200_OK

    #     )
class ProfileListCreateView(generics.ListCreateAPIView):
    queryset = Profile.objects.all().order_by('id')
    serializer_class = ProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)
        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    def list(self, request, *args, **kwargs):
    #     check_model_permission(
    #     request.user, "profile", "view"
    # )
        # profile_name = self.get_profile_name(request.user)

        # if profile_name not in ['admin', 'superadmin']:
        #     return Response(
        #         {"message": "You do not have permission for this."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        return super().list(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)
        if profile_name not in ['admin', 'superadmin']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        return super().create(request, *args, **kwargs)

    # def create(self, request, *args, **kwargs):
    #     # profile_name = self.get_profile_name(request.user)

    #     # if profile_name not in ['admin', 'superadmin']:
    #     #     return Response(
    #     #         {"message": "You do not have permission for this."},
    #     #         status=status.HTTP_403_FORBIDDEN
    #     #     )

    #     return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        profile_name = self.get_profile_name(self.request.user)
        serializer.save(
            created_by=self.request.user,
            is_default=(profile_name == "superadmin")
        )

    # def perform_create(self, serializer):
    #     serializer.save(
    #         created_by=self.request.user,
    #         is_default=True
    #     )


class ProfileDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Profile.objects.all()
    serializer_class = ProfileSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    
    def check_profile_permission(self, request, profile, action):
        logged_in_profile = self.get_profile_name(request.user)
        # Only Admin and Super Admin
        if logged_in_profile not in ['admin', 'superadmin']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        # Super Admin has full access
        if logged_in_profile == "superadmin":
            return None
        # From here, only Admin rules apply
        target_profile_name = self.get_profile_name(
            type('obj', (), {'profile': profile})()
        )
        # Admin cannot modify Super Admin profile
        if target_profile_name in ['admin', 'superadmin']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        # Admin cannot modify default/system profiles
        if profile.is_default:
            message = (
                "You do not have permission to update default profiles."
                if action == "update"
                else "You do not have permission to delete default profiles."
            )
            return Response(
                {"message": message},
                status=status.HTTP_403_FORBIDDEN
            )

        # Admin can modify only profiles created by an Admin
        creator_profile = (
            self.get_profile_name(profile.created_by)
            if profile.created_by else ""
        )

        if creator_profile != "admin":
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return None


    # def check_profile_permission(self, request, profile, action):
    #     logged_in_profile = self.get_profile_name(request.user)
    #     # Only Admin and Super Admin
    #     if logged_in_profile not in ['admin', 'superadmin']:
    #         return Response(
    #             {"message": "You do not have permission for this."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )
    #     # Default profile permissions
    #     if profile.is_default:
    #         # Admin cannot update or delete default profiles
    #         if logged_in_profile == 'admin':
    #             message = (
    #                 "You do not have permission to update default profiles."
    #                 if action == "update"
    #                 else "You do not have permission to delete default profiles."
    #             )
    #             return Response(
    #                 {"message": message},
    #                 status=status.HTTP_403_FORBIDDEN
    #             )
    #         # SuperAdmin can update and delete default profiles
    #         return None
    #     # Check profile creator
    #     creator_profile = (
    #         self.get_profile_name(profile.created_by)
    #         if profile.created_by else ""
    #     )
    #     # Admin cannot update/delete SuperAdmin-created profiles
    #     if (
    #         logged_in_profile == "admin"
    #         and creator_profile == "superadmin"
    #     ):
    #         return Response(
    #             {"message": "You do not have permission for this."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     return None

    

    # # Common permission check
    # def check_profile_permission(self, request, profile, action):

    #     logged_in_profile = self.get_profile_name(request.user)

    #     # Only Admin and Super Admin
    #     if logged_in_profile not in ['admin', 'superadmin']:
    #         return Response(
    #             {"message": "You do not have permission for this."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     # Default profiles cannot be updated or deleted
    #     if profile.is_default:
    #         message = (
    #             "This is default profile. It cannot be updated."
    #             if action == "update"
    #             else "This is default profile. It cannot be deleted."
    #         )

    #         return Response(
    #             {"message": message},
    #             status=status.HTTP_400_BAD_REQUEST
    #         )

    #     # Check profile creator
    #     creator_profile = (
    #         self.get_profile_name(profile.created_by)
    #         if profile.created_by else ""
    #     )

    #     # Admin cannot update/delete Super Admin-created profiles
    #     if (
    #         logged_in_profile == "admin"
    #         and creator_profile == "superadmin"
    #     ):
    #         return Response(
    #             {"message": "You do not have permission for this."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     return None

    # GET single profile
    def retrieve(self, request, *args, **kwargs):
        # profile_name = self.get_profile_name(request.user)
        # if profile_name not in ['admin', 'superadmin']:
        #     return Response(
        #         {"message": "You do not have permission for this."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        return super().retrieve(request, *args, **kwargs)

    # PUT
    def update(self, request, *args, **kwargs):
        profile = self.get_object()
        response = self.check_profile_permission(
            request, profile, "update"
        )

        if response:
            return response

        return super().update(request, *args, **kwargs)

    # PATCH
    def partial_update(self, request, *args, **kwargs):
        profile = self.get_object()

        response = self.check_profile_permission(
            request, profile, "update"
        )

        if response:
            return response

        return super().partial_update(request, *args, **kwargs)

    # DELETE
    def destroy(self, request, *args, **kwargs):
        profile = self.get_object()
        response = self.check_profile_permission(
            request, profile, "delete"
        )
        if response:
            return response
        profile.delete()

        return Response(
            {"message": "Profile deleted successfully."},
            status=status.HTTP_200_OK
        )


class ProjectTypeListCreateView(generics.ListCreateAPIView):
    queryset = ProjectType.objects.all().order_by('id')
    serializer_class = ProjectTypeSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # GET
    def get_queryset(self):
        profile_name = self.get_profile_name(self.request.user)

        queryset = ProjectType.objects.all().order_by('id')
        # Admin and Super Admin can GET all records
        if profile_name in ['admin', 'superadmin']:
            return queryset

        # Super Admin can GET all records
        # if profile_name == 'superadmin':
        #     return queryset

        # # Admin cannot GET Super Admin-created records
        # if profile_name == 'admin':
        #     return queryset.exclude(
        #         created_by__profile__name__iexact='Super Admin'
        #     )

        # Manager can GET only own created records
        if profile_name == 'manager':
            return queryset.filter(created_by=self.request.user)

        return ProjectType.objects.none()

    def list(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "projecttype", "view"
    ):
            return Response(
            {"error": "You do not have permission to view project types."},
            status=status.HTTP_403_FORBIDDEN
        )
        # profile_name = self.get_profile_name(request.user)

        # if profile_name not in ['admin', 'superadmin', 'manager']:
        #     return Response(
        #         {"message": "You do not have permission for this."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        return super().list(request, *args, **kwargs)

    # POST
    def create(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "projecttype", "create"
    ):
            return Response(
            {"error": "You do not have permission to create project types."},
            status=status.HTTP_403_FORBIDDEN
        )
            

        # profile_name = self.get_profile_name(request.user)

        # if profile_name not in ['admin', 'superadmin', 'manager']:
        #     return Response(
        #         {"message": "You do not have permission for this."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        profile_name = self.get_profile_name(self.request.user)
        serializer.save(
            created_by=self.request.user,
            is_default=profile_name in ['admin', 'superadmin']
        )

    # def perform_create(self, serializer):
    #     serializer.save(created_by=self.request.user)



class ProjectTypeDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ProjectType.objects.all()
    serializer_class = ProjectTypeSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # Common permission check
    def check_project_type_permission(self, request, project_type, action):
        logged_in_profile = self.get_profile_name(request.user)
        creator_profile = (
            self.get_profile_name(project_type.created_by)
            if project_type.created_by else ""
        )

        # GET
        if action == "retrieve":

            if logged_in_profile == "superadmin":
                return None

            if logged_in_profile == "admin":
                if creator_profile == "superadmin":
                    return Response(
                        {"message": "You do not have permission for this."},
                        status=status.HTTP_403_FORBIDDEN
                    )
                return None

            if logged_in_profile == "manager":
                if project_type.created_by_id == request.user.id:
                    return None

            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Only Super Admin, Admin and Manager can update/delete
        if logged_in_profile not in ['superadmin', 'admin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        # Default ProjectType cannot be updated or deleted by anyone except Super Admin
        if project_type.is_default and logged_in_profile != 'superadmin':
            message = (
                "This is default project type. It cannot be updated."
                if action == "update"
                else "This is default project type. It cannot be deleted."
            )

            return Response(
                {"message": message},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Default ProjectType cannot be updated or deleted
        # if project_type.is_default:
        #     message = (
        #         "This is default project type. It cannot be updated."
        #         if action == "update"
        #         else "This is default project type. It cannot be deleted."
        #     )

        #     return Response(
        #         {"message": message},
        #         status=status.HTTP_400_BAD_REQUEST
        #     )

        # Super Admin can update/delete all non-default records
        if logged_in_profile == "superadmin":
            return None

        # Admin cannot update/delete Super Admin-created records
        if logged_in_profile == "admin":
            if creator_profile == "superadmin":
                return Response(
                    {"message": "You do not have permission for this."},
                    status=status.HTTP_403_FORBIDDEN
                )
            return None

        # Manager can update/delete only own created records
        if logged_in_profile == "manager":
            if project_type.created_by_id == request.user.id:
                return None

        return Response(
            {"message": "You do not have permission for this."},
            status=status.HTTP_403_FORBIDDEN
        )

    # GET single
    def retrieve(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "projecttype", "view"
    ):
            return Response(
            {"error": "You do not have permission to view project types."},
            status=status.HTTP_403_FORBIDDEN
        )
            
        project_type = self.get_object()

        response = self.check_project_type_permission(
            request, project_type, "retrieve"
        )

        if response:
            return response

        return super().retrieve(request, *args, **kwargs)

    # PUT
    def update(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "projecttype", "update"
    ):
            return Response(
            {"error": "You do not have permission to update project types."},
            status=status.HTTP_403_FORBIDDEN
        )      
        project_type = self.get_object()
        response = self.check_project_type_permission(
            request, project_type, "update"
        )

        if response:
            return response

        return super().update(request, *args, **kwargs)

    # PATCH
    def partial_update(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "projecttype", "update"
    ):
            return Response(
            {"error": "You do not have permission to update project types."},
            status=status.HTTP_403_FORBIDDEN
        )
        project_type = self.get_object()
        response = self.check_project_type_permission(
            request, project_type, "update"
        )

        if response:
            return response

        return super().partial_update(request, *args, **kwargs)
  
    # DELETE
    def destroy(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "projecttype", "delete"
    ):
            return Response(
            {"error": "You do not have permission to delete project types."},
            status=status.HTTP_403_FORBIDDEN
        )
            
        project_type = self.get_object()
        response = self.check_project_type_permission(
            request, project_type, "delete"
        )

        if response:
            return response

        # Check related projects before delete
        if Project.objects.filter(project_type=project_type).exists():
            return Response(
                {
                    "message": "This project type is already assigned to a project and cannot be deleted."
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        project_type.delete()

        return Response(
            {"message": "Project type deleted successfully."},
            status=status.HTTP_200_OK
        )

    # def destroy(self, request, *args, **kwargs):
    #     project_type = self.get_object()
    #     response = self.check_project_type_permission(
    #         request, project_type, "delete"
    #     )

    #     if response:
    #         return response

    #     project_type.delete()

    #     return Response(
    #         {"message": "Project type deleted successfully."},
    #         status=status.HTTP_200_OK
    #     )

    def perform_update(self, serializer):
        serializer.save(modified_by=self.request.user)

class ProjectMappingListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # GET: List Project Mappings
    def get(self, request):
        if not check_model_permission(
        request.user, "projectmapping", "view"
    ):
            return Response(
            {"error": "You do not have permission to view project mappings."},
            status=status.HTTP_403_FORBIDDEN
        )  
        profile_name = self.get_profile_name(request.user)
        # if profile_name not in [
        #     "admin", "superadmin", "manager", "teamleader"
        # ]:
        #     return Response(
        #         {"error": "You do not have permission to view project mappings."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        mappings = (
            ProjectMapping.objects
            .select_related(
                "project",
                "project__project_type",
                "project__project_status",
                "project__manager"
            )
            .prefetch_related(
                "team_leaders",
                "team_leaders__profile",
                "developers",
                "developers__profile"
            )
            .filter(project__is_deleted=False)
            .order_by("-id")
        )

        # Admin cannot see Super Admin-created mappings
        # if profile_name == "admin":
        #     mappings = mappings.exclude(
        #         created_by__profile__name__iexact="Super Admin"
        #     )

        # Manager can see only self-created mappings
        if profile_name == "manager":
            mappings = mappings.filter(
                created_by=request.user
            )

        # Team Leader can see self-created
        if profile_name == "teamleader":
            mappings = mappings.filter(
                Q(created_by=request.user) |
                Q(modified_by=request.user)
            ).distinct()
        # elif profile_name == "teamleader":
        #     mappings = mappings.filter(
        #         created_by=request.user
        #     )
        # elif profile_name == "teamleader":
        #     mappings = mappings.filter(
        #         Q(created_by=request.user) |
        #         Q(team_leaders=request.user)
        #     ).distinct()

        paginator = PageNumberPagination()
        paginated_mappings = paginator.paginate_queryset(
            mappings, request
        )

        serializer = ProjectMappingSerializer(
            paginated_mappings,
            many=True,
            context={"request": request}
        )

        return paginator.get_paginated_response(serializer.data)

    # POST: Create Project Mapping
    def post(self, request):
        if not check_model_permission(
            request.user, "projectmapping", "create"
        ):
            return Response(
                {"error": "You do not have permission to create project mappings."},
                status=status.HTTP_403_FORBIDDEN
            )
        profile_name = self.get_profile_name(request.user)
        # if profile_name not in [
        #     "manager", "admin", "superadmin", "teamleader"
        # ]:
        #     return Response(
        #         {"error": "You do not have permission to create project mapping."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        # TeamLeader can send only project and developers
        if profile_name == "teamleader":
            if set(request.data.keys()) != {"project", "developers"}:
                return Response(
                    {"error": "You do not have permission."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        serializer = ProjectMappingSerializer(
            data=request.data,
            context={"request": request}
        )

        if serializer.is_valid():

            project_id = serializer.validated_data.get("project")

            # Check existing mapping for this project
            if ProjectMapping.objects.filter(
                project_id=project_id
            ).exists():
                return Response(
                    {
                        "error": "Mapping already exists for this project. Please use PATCH to update it."
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            mapping = serializer.save(
                created_by=request.user,
                modified_by=request.user
            )

            response_serializer = ProjectMappingSerializer(
                mapping,
                context={"request": request}
            )

            return Response(
                {
                    "message": "Project mapping created successfully.",
                    "data": response_serializer.data
                },
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    def patch(self, request):
        if not check_model_permission(
            request.user, "projectmapping", "update"
        ):
            return Response(
                {"error": "You do not have permission to update project mappings."},
                status=status.HTTP_403_FORBIDDEN
            )
        profile_name = self.get_profile_name(request.user)
        # if profile_name not in ["manager", "admin", "superadmin", "teamleader"]:
        #     return Response(
        #         {"error": "You do not have permission to update project mapping."},
        #         status=403
        #     )

        # TeamLeader can update only developers
        if profile_name == "teamleader":
            if set(request.data.keys()) != {"project", "developers"}:
                return Response(
                    {"error": "You can only update developers."},
                    status=400
                )
        project_id = request.data.get("project")

        if not project_id:
            return Response(
                {"error": "Project ID is required."},
                status=400
            )
        # Find existing mapping using Project ID
        try:
            mapping = ProjectMapping.objects.get(
                project_id=project_id,
                project__is_deleted=False
            )
        except ProjectMapping.DoesNotExist:
            return Response(
                {"error": "Project mapping does not exist for this project."},
                status=404
            )
        except ProjectMapping.MultipleObjectsReturned:
            return Response(
                {"error": "Multiple mappings found for this project."},
                status=400
            )
        # TeamLeader can access only their own/assigned mapping
        if profile_name == "teamleader":
            if not (
                mapping.created_by_id == request.user.id
                or mapping.team_leaders.filter(id=request.user.id).exists()
            ):
                return Response(
                    {"error": "You do not have permission to update this mapping."},
                    status=403
                )

        elif profile_name == "manager":
            if mapping.created_by_id != request.user.id:
                return Response(
                    {"error": "You do not have permission to update this mapping."},
                    status=403
                )

        elif profile_name == "admin":
            if (
                mapping.created_by
                and self.get_profile_name(mapping.created_by) == "superadmin"
            ):
                return Response(
                    {"error": "You cannot update a Super Admin's mapping."},
                    status=403
                )

        serializer = ProjectMappingSerializer(
            mapping,
            data=request.data,
            partial=True,
            context={"request": request}
        )

        if serializer.is_valid():
            updated_mapping = serializer.save(modified_by=request.user)
            response_serializer = ProjectMappingSerializer(
                updated_mapping,
                context={"request": request}
            )

            return Response(
                {
                    "message": "Project mapping updated successfully.",
                    "data": response_serializer.data
                },
                status=200
            )

        return Response(serializer.errors, status=400)

class ProjectMappingDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)
        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )
    # Common object permission
    def get_object(self, request, pk):
        profile_name = self.get_profile_name(request.user)
        if profile_name not in [
            "admin", "superadmin", "manager", "teamleader"
        ]:
            return None

        mappings = (
            ProjectMapping.objects
            .select_related(
                "project",
                "project__project_type",
                "project__project_status",
                "project__manager"
            )
            .prefetch_related(
                "team_leaders",
                "team_leaders__profile",
                "developers",
                "developers__profile"
            )
            .filter(
                id=pk,
                project__is_deleted=False
            )
        )

        # Super Admin can access all mappings
        if profile_name == "superadmin":
            pass

        # Admin cannot access Super Admin-created mappings
        elif profile_name == "admin":
            mappings = mappings.exclude(
                created_by__profile__name__iexact="Super Admin"
            )

        # Manager can access only self-created mappings
        elif profile_name == "manager":
            mappings = mappings.filter(
                created_by=request.user
            )

        # Team Leader can access created and assigned mappings
        elif profile_name == "teamleader":
            mappings = mappings.filter(
                Q(created_by=request.user) |
                Q(team_leaders=request.user)
            ).distinct()

        return mappings.first()

    # GET: Retrieve Mapping
    def get(self, request, pk):
        if not check_model_permission(
            request.user, "projectmapping", "view"
        ):
            return Response(
                {"error": "You do not have permission to view project mappings."},
                status=status.HTTP_403_FORBIDDEN
            )
        mapping = self.get_object(request, pk)

        if mapping is None:
            return Response(
                {"error": "You do not have permission to view this mapping."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = ProjectMappingSerializer(
            mapping,
            context={"request": request}
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )

    # PUT: Complete Update
    def put(self, request, pk):
        if not check_model_permission(
            request.user, "projectmapping", "update"
        ):
            return Response(
                {"error": "You do not have permission to update project mappings."},
                status=status.HTTP_403_FORBIDDEN
            )
        profile_name = self.get_profile_name(request.user)

        # if profile_name not in [
        #     "superadmin", "admin", "manager", "teamleader"
        # ]:
        #     return Response(
        #         {"error": "You do not have permission to update project mapping."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        mapping = self.get_object(request, pk)

        if mapping is None:
            return Response(
                {"error": "Mapping not found or you do not have permission."},
                status=status.HTTP_404_NOT_FOUND
            )

        # TeamLeader can update only developers
        if profile_name == "teamleader":
            if not request.data or set(request.data.keys()) != {"developers"}:
                return Response(
                    {"error": "TeamLeader can update only the developers field."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            serializer = ProjectMappingSerializer(
                mapping,
                data=request.data,
                partial=True,
                context={"request": request}
            )

        else:
            serializer = ProjectMappingSerializer(
                mapping,
                data=request.data,
                context={"request": request}
            )

        if serializer.is_valid():
            updated_mapping = serializer.save(
                modified_by=request.user
            )

            response_serializer = ProjectMappingSerializer(
                updated_mapping,
                context={"request": request}
            )

            return Response(
                {
                    "message": "Project mapping updated successfully.",
                    "data": response_serializer.data
                },
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
    # PATCH: Partial Update / Remove TeamLeader
    @transaction.atomic
    def patch(self, request, pk):
        if not check_model_permission(
            request.user, "projectmapping", "update"
        ):
            return Response(
                {"error": "You do not have permission to update project mappings."},
                status=status.HTTP_403_FORBIDDEN
            )
        profile_name = self.get_profile_name(request.user)
        # if profile_name not in [
        #     "superadmin", "admin", "manager", "teamleader"
        # ]:
        #     return Response(
        #         {"error": "You do not have permission to update project mapping."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        mapping = self.get_object(request, pk)

        if mapping is None:
            return Response(
                {"error": "Mapping not found or you do not have permission."},
                status=status.HTTP_404_NOT_FOUND
            )

        data = request.data.copy()

        # TeamLeader can update only developers
        if profile_name == "teamleader":
            if not data or set(data.keys()) != {"developers"}:
                return Response(
                    {"error": "TeamLeader can update only the developers field."},
                    status=status.HTTP_400_BAD_REQUEST
                )

        # Remove selected TeamLeaders
        if "remove_team_leaders" in data:

            if profile_name == "teamleader":
                return Response(
                    {"error": "TeamLeader cannot remove TeamLeaders."},
                    status=status.HTTP_403_FORBIDDEN
                )

            remove_ids = data.pop("remove_team_leaders")

            if not isinstance(remove_ids, list):
                return Response(
                    {"error": "remove_team_leaders must be a list of IDs."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if not all(type(user_id) is int for user_id in remove_ids):
                return Response(
                    {"error": "TeamLeader IDs must be integers."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            current_ids = set(
                mapping.team_leaders.values_list("id", flat=True)
            )

            invalid_ids = set(remove_ids) - current_ids

            if invalid_ids:
                return Response(
                    {
                        "error": "Some TeamLeader IDs are not assigned to this project.",
                        "invalid_ids": list(invalid_ids)
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )

            if remove_ids:
                clear_teamleader_assignments(
                    mapping,
                    remove_ids
                )

                mapping.team_leaders.remove(*remove_ids)

                mapping.modified_by = request.user
                mapping.save(update_fields=["modified_by"])

        # If only TeamLeader removal was requested
        if not data:
            response_serializer = ProjectMappingSerializer(
                mapping,
                context={"request": request}
            )

            return Response(
                {
                    "message": "TeamLeader removed successfully.",
                    "data": response_serializer.data
                },
                status=status.HTTP_200_OK
            )

        # Handle remaining PATCH fields
        serializer = ProjectMappingSerializer(
            mapping,
            data=data,
            partial=True,
            context={"request": request}
        )

        if serializer.is_valid():
            updated_mapping = serializer.save(
                modified_by=request.user
            )

            response_serializer = ProjectMappingSerializer(
                updated_mapping,
                context={"request": request}
            )

            return Response(
                {
                    "message": "Project mapping updated successfully.",
                    "data": response_serializer.data
                },
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

     # PATCH: Partial Update
    # @transaction.atomic
    # def patch(self, request, pk):
    #     profile_name = self.get_profile_name(request.user)

    #     if profile_name not in [
    #         "superadmin", "admin", "manager", "teamleader"
    #     ]:
    #         return Response(
    #             {"error": "You do not have permission to update project mapping."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     mapping = self.get_object(request, pk)

    #     if mapping is None:
    #         return Response(
    #             {"error": "Mapping not found or you do not have permission."},
    #             status=status.HTTP_404_NOT_FOUND
    #         )

    #     # TeamLeader can update only developers
    #     if profile_name == "teamleader":
    #         if not request.data or set(request.data.keys()) != {"developers"}:
    #             return Response(
    #                 {"error": "TeamLeader can update only the developers field."},
    #                 status=status.HTTP_400_BAD_REQUEST
    #             )

    #     serializer = ProjectMappingSerializer(
    #         mapping,
    #         data=request.data,
    #         partial=True,
    #         context={"request": request}
    #     )

    #     if serializer.is_valid():

    #         removed_teamleader_ids = []

    #         if "team_leaders" in serializer.validated_data:
    #             old_teamleader_ids = set(
    #                 mapping.team_leaders.values_list("id", flat=True)
    #             )

    #             new_teamleader_ids = {
    #                 teamleader.id
    #                 for teamleader in serializer.validated_data["team_leaders"]
    #             }

    #             removed_teamleader_ids = list(
    #                 old_teamleader_ids - new_teamleader_ids
    #             )

    #         updated_mapping = serializer.save(
    #             modified_by=request.user
    #         )

    #         if removed_teamleader_ids:
    #             clear_teamleader_assignments(
    #                 updated_mapping,
    #                 removed_teamleader_ids
    #             )

    #         response_serializer = ProjectMappingSerializer(
    #             updated_mapping,
    #             context={"request": request}
    #         )

    #         return Response(
    #             {
    #                 "message": "Project mapping updated successfully.",
    #                 "data": response_serializer.data
    #             },
    #             status=status.HTTP_200_OK
    #         )

    #     return Response(
    #         serializer.errors,
    #         status=status.HTTP_400_BAD_REQUEST
    #     )

    

    # PATCH: Partial Update / Delete
    # def patch(self, request, pk):
    #     profile_name = self.get_profile_name(request.user)

    #     if profile_name not in [
    #         "superadmin", "admin", "manager", "teamleader"
    #     ]:
    #         return Response(
    #             {"error": "You do not have permission to update or delete project mapping."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     mapping = self.get_object(request, pk)

    #     if mapping is None:
    #         return Response(
    #             {"error": "Mapping not found or you do not have permission."},
    #             status=status.HTTP_404_NOT_FOUND
    #         )

    #     # TeamLeader can update only developers
    #     if profile_name == "teamleader":
    #         if not request.data or set(request.data.keys()) != {"developers"}:
    #             return Response(
    #                 {"error": "TeamLeader can update only the developers field."},
    #                 status=status.HTTP_400_BAD_REQUEST
    #             )

    #     else:
    #         # Empty body means delete mapping
    #         if not request.data:
    #             mapping.delete()

    #             return Response(
    #                 {"message": "Project mapping deleted successfully."},
    #                 status=status.HTTP_200_OK
    #             )

    #     serializer = ProjectMappingSerializer(
    #         mapping,
    #         data=request.data,
    #         partial=True,
    #         context={"request": request}
    #     )

    #     if serializer.is_valid():
    #         updated_mapping = serializer.save(
    #             modified_by=request.user
    #         )

    #         response_serializer = ProjectMappingSerializer(
    #             updated_mapping,
    #             context={"request": request}
    #         )

    #         return Response(
    #             {
    #                 "message": "Project mapping updated successfully.",
    #                 "data": response_serializer.data
    #             },
    #             status=status.HTTP_200_OK
    #         )

    #     return Response(
    #         serializer.errors,
    #         status=status.HTTP_400_BAD_REQUEST
    #     )

class ProfileUsersByIdView(APIView):
    permission_classes = [AllowAny]
    def get(self, request, profile_id):
        profile = get_object_or_404(Profile, pk=profile_id)
        users = User.objects.filter(
            profile=profile,
            status='Active'
        ).order_by('id')

        return Response({
            'profile': {
                'id': profile.id,
                'name': profile.name,
            },
            'users': [
                {
                    'id': user.id,
                    'name': (
                        f"{user.first_name or ''} "
                        f"{user.last_name or ''}"
                    ).strip(),
                    'email': user.email,
                }
                for user in users
            ]
        })


class ProfileUsersByNameView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, profile_name):
        profile = get_object_or_404(
            Profile,
            name__iexact=profile_name
        )
        users = User.objects.filter(
            profile=profile,
            status='Active'
        ).order_by('id')
        return Response({
            'profile': {
                'id': profile.id,
                'name': profile.name,
            },
            'users': [
                {
                    'id': user.id,
                    'name': (
                        f"{user.first_name or ''} "
                        f"{user.last_name or ''}"
                    ).strip(),
                    'email': user.email,
                }
                for user in users
            ]
        })
class InactiveRecordsAPI(APIView): # show the list of inactive users, clients and projects
    permission_classes = [AllowAny]
    def get(self, request):
        record_type = request.query_params.get('type', '').lower() # request.query_parms.get() use to access quiry parameter of url
        if record_type == 'user':
            records = User.objects.filter(status='Inactive').order_by('-id') # only inactive users
            serializer_class = UserSerializer

        elif record_type == 'client':
            records = Client.objects.filter(
                status='Inactive'
            ).order_by('-id')
            serializer_class = ClientSerializer

        elif record_type == 'project':
            records = Project.objects.filter(
                is_deleted=True
            ).prefetch_related('attachments').order_by('-id') # fetch objects efficiently
            serializer_class = ProjectSerializer

        else:
            return Response(
                {"error": "Invalid type. Please use user, client, or project."},
                status=status.HTTP_400_BAD_REQUEST
            )

        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(records, request)

        if record_type == 'project':
            serializer = serializer_class(page,many=True,context={'request': request})
        else:
            serializer = serializer_class(page, many=True)
        return paginator.get_paginated_response(serializer.data)



class MassUpdateAPI(APIView):
    permission_classes = [IsAuthenticated]
    # Only these fields can be mass updated.
    ALLOWED_FIELDS = {
        'user': [
                'first_name', 'last_name', 'profile', 'date_of_birth',
                'gender', 'nationality', 'image', 'blood_group',
                'emergency_contact_name', 'emergency_contact_number',
                'emergency_contact_relationship',
            ],
        'client': [
            'first_name', 'last_name', 'address', 'country',
            'contact_number',
        ],
        'project': [
            'project_type', 'description', 'project_status',
            'client', 'client_user', 'manager', 'start_date',
            'date_of_completion',
        ],
        'task': [
            'project', 'assign_to', 'description', 'status',
            'deadline_date', 'completion_date',
        ],
        'subtask': [
            'task', 'assign_to', 'description', 'status',
            'deadline_date', 'completion_date',
        ],
    }
    SERIALIZERS = {
        'user': UserSerializer,
        'client': ClientSerializer,
        'project': ProjectSerializer,
        'task': ProjectTaskSerializer,
        'subtask': ProjectSubTaskSerializer,
    }
    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)
        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )
    # Get active records
    def get_model_queryset(self, model):
        if model == 'user':
            return User.objects.filter(status='Active')
        if model == 'client':
            return Client.objects.filter(status='Active')
        if model == 'project':
            return Project.objects.filter(is_deleted=False)
        if model == 'task':
            return ProjectTask.objects.filter(is_deleted=False)
        if model == 'subtask':
            return ProjectSubTask.objects.filter(is_deleted=False)
        return None

    # Get all records including inactive/deleted
    def get_all_model_queryset(self, model):
        if model == 'user':
            return User.objects.all()
        if model == 'client':
            return Client.objects.all()
        if model == 'project':
            return Project.objects.all()
        if model == 'task':
            return ProjectTask.objects.all()
        if model == 'subtask':
            return ProjectSubTask.objects.all()
        return None

    # Check permission for each record
    def has_update_permission(self, user, obj, model, data):
        profile_name = self.get_profile_name(user)
        creator_profile = (
            self.get_profile_name(obj.created_by)
            if getattr(obj, 'created_by', None)
            else ""
        )

        # USER
        if model == 'user':
            if profile_name == 'superadmin':
                return True
            if profile_name == 'admin':
                return creator_profile != 'superadmin'
            return obj.id == user.id

        # CLIENT
        if model == 'client':
            if profile_name in ['admin', 'superadmin']:
                return True
            return obj.created_by_id == user.id

        # PROJECT
        if model == 'project':
            accessible_projects = get_accessible_projects(
                user,
                Project.objects.filter(is_deleted=False)
            )
            if not accessible_projects.filter(id=obj.id).exists():
                return False

            return can_update_project(user, obj, data)

        # TASK
        if model == 'task':
            accessible_tasks = get_accessible_tasks(
                user,
                ProjectTask.objects.filter(is_deleted=False)
            )
            if not accessible_tasks.filter(id=obj.id).exists():
                return False
            return can_update_task(user, obj, data)
            # task_detail = ProjectTaskDetailAPI()
            # return task_detail.has_task_modify_permission(user,obj)
        
        # SUBTASK
        if model == 'subtask':
            accessible_subtasks = get_accessible_subtasks(
                user,
                ProjectSubTask.objects.filter(is_deleted=False)
            )

            if not accessible_subtasks.filter(id=obj.id).exists():
                return False

            return has_modify_subtask_permission(
                user,
                obj,
                data
            )

        return False

    @transaction.atomic
    def post(self, request):
        # Get request data
        model = request.data.get('model')
        ids = request.data.get('ids')
        field = request.data.get('field')

        # Model validation
        if not isinstance(model, str):
            return Response(
                {'error': 'Please provide a valid model name.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        model = model.strip().casefold()
        if model not in self.ALLOWED_FIELDS:
            return Response(
                {
                    'error': 'Invalid model name.',
                    # 'allowed_models': list(self.ALLOWED_FIELDS.keys())
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        # Model-level permission check
        permission_models = {
            'user': 'user',
            'client': 'client',
            'project': 'project',
            'task': 'project_task',
            'subtask': 'project_subtask',
        }
        # IDs validation
        if not isinstance(ids, list) or not ids:
            return Response(
                {'error': 'Please provide a non-empty list of IDs.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if any(type(pk) is not int or pk <= 0 for pk in ids):
            return Response(
                {'error': 'IDs must be positive integers.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        if len(ids) != len(set(ids)):
            return Response(
                {'error': 'Duplicate IDs are not allowed.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Field validation
        if not isinstance(field, str) or not field.strip():
            return Response(
                {'error': 'Please provide a valid field name.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        field = field.strip()
        if ',' in field:
            return Response(
                {
                    'error': 'Only one field can be updated at a time.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if field not in self.ALLOWED_FIELDS[model]:
            return Response(
                {
                    'error': f'{field} cannot be mass updated for {model}.',
                    'allowed_fields': self.ALLOWED_FIELDS[model]
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Value validation
        if 'value' not in request.data:
            return Response(
                {'error': 'Please provide a value to update.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        value = request.data.get('value')
        # Check missing, inactive and deleted records
        all_queryset = self.get_all_model_queryset(model)
        active_queryset = self.get_model_queryset(model)

        # Get all existing IDs
        existing_ids = set(
            all_queryset.filter(id__in=ids).values_list('id', flat=True)
        )

        # IDs which do not exist
        missing_ids = [
            pk for pk in ids
            if pk not in existing_ids
        ]

        # Missing IDs: stop the request
        if missing_ids:
            return Response(
                {
                    'error': f'Some {model} records do not exist.',
                    'missing_ids': missing_ids
                },
                status=status.HTTP_404_NOT_FOUND
            )

        # Get active IDs
        active_ids = set(
            active_queryset.filter(id__in=ids).values_list('id', flat=True)
        )

        # IDs which exist but are inactive/deleted
        inactive_ids = [
            pk for pk in ids
            if pk not in active_ids
        ]

        # For Project, Task and SubTask:
        # Skip deleted records and continue with active records.
        if model in ['project', 'task', 'subtask']:
            deleted_ids = inactive_ids

        else:
            # Preserve existing behavior for inactive User/Client
            deleted_ids = []

            if inactive_ids:
                return Response(
                    {
                        'error': f'Some {model} records are inactive.',
                        'inactive_ids': inactive_ids
                    },
                    status=status.HTTP_404_NOT_FOUND
                )

        # If all requested records are deleted
        if len(deleted_ids) == len(ids):
            return Response(
                {
                    'error': f'All requested {model} records are deleted.',
                    'deleted_ids': deleted_ids
                },
                status=status.HTTP_404_NOT_FOUND
            )
        # Get only active records
        objects = list(
            active_queryset.filter(id__in=ids)
        )
        objects_dict = {
            obj.id: obj for obj in objects
        }
        # Maintain request order but skip deleted/inactive IDs
        active_request_ids = [
            pk for pk in ids
            if pk in active_ids
        ]
        objects = [
            objects_dict[pk] for pk in active_request_ids
        ]
        update_data = {
            field: value
        }
        # Check permission for ALL records first
        unauthorized_ids = []
        for obj in objects:
            if not self.has_update_permission(
                request.user,
                obj,
                model,
                update_data
            ):
                unauthorized_ids.append(obj.id)

        if unauthorized_ids:
            return Response(
                {
                    'error': f'You do not have permission to update some {model} records.',
                    'failed_ids': unauthorized_ids
                },
                status=status.HTTP_403_FORBIDDEN
            )

        # Serializer validation for ALL records
        serializer_class = self.SERIALIZERS[model]

        validated_serializers = []
        validation_errors = {}

        for obj in objects:

            serializer = serializer_class(
                obj,
                data=update_data,
                partial=True,
                context={'request': request}
            )

            if serializer.is_valid():
                validated_serializers.append(serializer)

            else:
                validation_errors[obj.id] = serializer.errors

        if validation_errors:
            return Response(
                {
                    'error': 'Mass update validation failed. No records were updated.',
                    'validation_errors': validation_errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        # Save all records
        for serializer in validated_serializers:
            serializer.save(
                modified_by=request.user
            )

        # Success response
        response_data = {
            'message': (
                f'{len(objects)} {model} records updated successfully.'
            ),
            'model': model,
            'field': field,
            'updated_ids': [obj.id for obj in objects]
        }

        # Add skipped deleted IDs in response
        if deleted_ids:
            response_data['skipped_ids'] = deleted_ids

            response_data['errors'] = [
                {
                    'id': pk,
                    'error': f'{model.title()} is soft deleted. Record was skipped.'
                }
                for pk in deleted_ids
            ]

        return Response(
            response_data,
            status=status.HTTP_200_OK
        )

class MassDeleteAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)
        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # GET ACTIVE RECORDS
    def get_model_queryset(self, model):
        if model == 'user':
            return User.objects.filter(status='Active')
        if model == 'client':
            return Client.objects.filter(status='Active')
        if model == 'project':
            return Project.objects.filter(is_deleted=False)
        if model == 'task':
            return ProjectTask.objects.filter(
                is_deleted=False
            ).select_related(
                'project',
                'created_by__profile'
            )

        if model == 'subtask':
            return ProjectSubTask.objects.filter(
                is_deleted=False
            ).select_related(
                'task',
                'task__project',
                'created_by__profile'
            )

        if model == 'task_comment':
            return TaskComment.objects.filter(
                Q(task__is_deleted=False) |
                Q(subtask__is_deleted=False)
            ).select_related(
                'created_by__profile',
                'task',
                'subtask',
                'subtask__task'
            )

        return None

    # CHECK DELETE PERMISSIONS
    def has_permission(self, user, obj, model):
        profile_name = self.get_profile_name(user)
        # USER
        if model == 'user':
            if profile_name == 'superadmin':
                return True

            if profile_name == 'admin':
                creator_profile = self.get_profile_name(
                    obj.created_by
                )
                return creator_profile != 'superadmin'

            return False

        # CLIENT
        if model == 'client':

            if profile_name in ['admin', 'superadmin']:
                return True

            return obj.created_by_id == user.id

        # PROJECT
        if model == 'project':

            if not is_admin_or_super_admin(user):
                return False

            accessible_projects = get_accessible_projects(
                user,
                Project.objects.filter(is_deleted=False)
            )

            if not accessible_projects.filter(id=obj.id).exists():
                return False

            return can_delete_project(user, obj)

        # TASK
        if model == 'task':
            task_detail = ProjectTaskDetailAPI()
            return task_detail.has_task_delete_permission(
                user,
                obj
            )

        # SUBTASK
        if model == 'subtask':
            accessible_subtasks = get_accessible_subtasks(
                user,
                ProjectSubTask.objects.filter(is_deleted=False)
            )
            if not accessible_subtasks.filter(id=obj.id).exists():
                return False
            return has_delete_subtask_permission(
                user,
                obj
            )

        # TASK COMMENT
        if model == 'task_comment':
            accessible_comments = get_accessible_task_comments(
                user,
                TaskComment.objects.filter(id=obj.id)
            )

            return (
                accessible_comments.exists()
                and can_delete_task_comment(user, obj)
            )

        return False

    # PERFORM DELETE
    def perform_delete(self, obj, model, user):

        # USER - SOFT DELETE
        if model == 'user':

            obj.status = 'Inactive'
            obj.modified_by = user

            obj.save(update_fields=[
                'status',
                'modified_by',
                'modified_at'
            ])

            return

        # CLIENT - SOFT DELETE
        if model == 'client':

            obj.status = 'Inactive'
            obj.modified_by = user

            obj.save(update_fields=[
                'status',
                'modified_by',
                'modified_at'
            ])

            return

        # PROJECT - SOFT DELETE
        if model == 'project':

            obj.is_deleted = True
            obj.deleted_at = timezone.now()
            obj.modified_by = user

            obj.save(update_fields=[
                'is_deleted',
                # 'deleted_at',
                'modified_by',
                'modified_at'
            ])

            return

        # TASK - SOFT DELETE
        if model == 'task':

            obj.is_deleted = True
            obj.modified_by = user

            obj.save(update_fields=[
                'is_deleted',
                'modified_by',
                'modified_at'
            ])

            return

        # SUBTASK - SOFT DELETE
        if model == 'subtask':

            obj.is_deleted = True
            obj.modified_by = user

            obj.save(update_fields=[
                'is_deleted',
                'modified_by',
                'modified_at'
            ])

            return

        # TASK COMMENT - HARD DELETE
        if model == 'task_comment':
            obj.delete()
            return

    # MASS DELETE API
    @transaction.atomic
    def post(self, request):
        model = request.data.get('model')
        ids = request.data.get('ids')
        allowed_models = ['user','client', 'project','task','subtask','task_comment']
        # MODEL VALIDATION
        if not isinstance(model, str):
            return Response(
                {
                    'error': 'Please provide a valid model name.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        model = model.strip().casefold()
        if model not in allowed_models:
            return Response(
                {
                    'error': 'Invalid model name.',
                    'allowed_models': allowed_models
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        # Model-level permission check
        permission_models = {
            'user': 'user',
            'client': 'client',
            'project': 'project',
            'task': 'project_task',
            'subtask': 'project_subtask',
            'task_comment': 'task_comment',
        }
        # IDS VALIDATION
        if not isinstance(ids, list) or not ids:
            return Response(
                {
                    'error': 'Please provide a non-empty list of IDs.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        if any(type(pk) is not int or pk <= 0 for pk in ids):
            return Response(
                {
                    'error': 'IDs must be positive integers.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        if len(ids) != len(set(ids)):
            return Response(
                {
                    'error': 'Duplicate IDs are not allowed.'
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        # GET RECORDS
        queryset = self.get_model_queryset(model)
        objects = list(queryset.filter(id__in=ids))
        found_ids = {obj.id for obj in objects}
        missing_ids = [
            pk for pk in ids
            if pk not in found_ids
        ]

        deleted_ids = []
        unauthorized_ids = []

        for obj in objects:
            if self.has_permission(request.user, obj, model):
                self.perform_delete(obj, model, request.user)
                deleted_ids.append(obj.id)
            else:
                unauthorized_ids.append(obj.id)

        response_data = {
            'message': 'Mass delete process completed.',
            'model': model,
            'deleted_ids': deleted_ids,
            'unauthorized': {
                'ids': unauthorized_ids,
                'error': (
                    'You do not have permission to delete these records.'
                    if unauthorized_ids else None
                )
            },
            'missing': {
                'ids': missing_ids,
                'error': (
                    'These records do not exist or are already deleted.'
                    if missing_ids else None
                )
            }
        }

        if not deleted_ids:
            response_data['message'] = 'No records were deleted.'

        return Response(
            response_data,
            status=status.HTTP_200_OK
        )

class RestoreUserAPI(APIView):
    permission_classes = [AllowAny]
    def patch(self, request, ids=None):
        # Get IDs from URL or request body
        if ids is not None:
            ids = ids.split(',')
        else:
            ids = request.data.get('ids', [])

        # Validate IDs
        if not isinstance(ids, list):
            return Response(
                {"error": "Please provide IDs as a list."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not ids:
            return Response(
                {"error": "Please provide at least one user ID."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            ids = list(dict.fromkeys(int(user_id) for user_id in ids))
        except (ValueError, TypeError):
            return Response(
                {"error": "All IDs must be valid integers."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Find inactive users
        inactive_users = User.objects.filter(id__in=ids,status='Inactive' )
        restored_ids = list(inactive_users.values_list('id', flat=True) )
     
        # Restore inactive users
        inactive_users.update(status='Active')

        # Find already active users
        active_ids = list(User.objects.filter(id__in=ids,status='Active').values_list('id', flat=True))
        skipped_ids = [user_id for user_id in ids
            if user_id in active_ids and user_id not in restored_ids
        ]
        # Find IDs that do not exist
        existing_ids = set(
            User.objects.filter(id__in=ids)
            .values_list('id', flat=True)
        )

        not_found_ids = [user_id for user_id in ids
            if user_id not in existing_ids
        ]

        # Prepare response message
        if restored_ids:
            message = (
                f"{len(restored_ids)} user(s) restored successfully."
            )
        elif skipped_ids and not not_found_ids:
            message = "All provided users are already active."
        else:
            message = "No inactive users found to restore."

        response_data = {
            "message": message,
            "restored_ids": restored_ids,
            "skipped_ids": skipped_ids
        }
        if not_found_ids:
            response_data["not_found_ids"] = not_found_ids

        return Response(
            response_data,
            status=status.HTTP_200_OK
        )
    
class RestoreClientAPI(APIView):
    permission_classes = [AllowAny]
    def patch(self, request, ids=None):
        # Get IDs from URL or request body
        if ids is not None:
            ids = ids.split(',')
        else:
            ids = request.data.get('ids', [])

        # Validate IDs
        if not isinstance(ids, list):
            return Response(
                {"error": "Please provide IDs as a list."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not ids:
            return Response(
                {"error": "Please provide at least one client ID."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            ids = list(dict.fromkeys(int(client_id) for client_id in ids))
        except (ValueError, TypeError):
            return Response(
                {"error": "All IDs must be valid integers."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Find inactive clients
        inactive_clients = Client.objects.filter(
            id__in=ids,
            status='Inactive'
        )

        restored_ids = list(
            inactive_clients.values_list('id', flat=True)
        )

        # Restore inactive clients
        inactive_clients.update(status='Active')

        # Find already active clients
        active_ids = list(
            Client.objects.filter(
                id__in=ids,
                status='Active'
            ).values_list('id', flat=True)
        )

        skipped_ids = [
            client_id for client_id in ids
            if client_id in active_ids and client_id not in restored_ids
        ]

        # Find IDs that do not exist
        existing_ids = set(
            Client.objects.filter(id__in=ids)
            .values_list('id', flat=True)
        )

        not_found_ids = [
            client_id for client_id in ids
            if client_id not in existing_ids
        ]

        # Prepare response message
        if restored_ids:
            message = f"{len(restored_ids)} client(s) restored successfully."
        elif skipped_ids and not not_found_ids:
            message = "All provided clients are already active."
        else:
            message = "No inactive clients found to restore."

        response_data = {
            "message": message,
            "restored_ids": restored_ids,
            "skipped_ids": skipped_ids
        }

        if not_found_ids:
            response_data["not_found_ids"] = not_found_ids

        return Response(
            response_data,
            status=status.HTTP_200_OK
        )

class RestoreProjectAPI(APIView):
    permission_classes = [IsAuthenticated]
    def patch(self, request, ids=None):
        # Only Admin and Super Admin can restore projects
        if not is_admin_or_super_admin(request.user):
            return Response(
                {
                    "error": "You do not have permission to restore projects."
                },
                status=status.HTTP_403_FORBIDDEN
            )
        # Get IDs from URL or request body
        if ids is not None:
            ids = ids.split(',')
        else:
            ids = request.data.get('ids', [])

        # Validate IDs
        if not isinstance(ids, list):
            return Response(
                {"error": "Please provide IDs as a list."},
                status=status.HTTP_400_BAD_REQUEST
            )
        if not ids:
            return Response(
                {"error": "Please provide at least one project ID."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            ids = list(dict.fromkeys(int(project_id) for project_id in ids))
        except (ValueError, TypeError):
            return Response(
                {"error": "All IDs must be valid integers."},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Find deleted projects
        deleted_projects = Project.objects.filter(
            id__in=ids,
            is_deleted=True
        )

        restored_ids = list(
            deleted_projects.values_list('id', flat=True)
        )
        # Restore deleted projects
        deleted_projects.update(
        is_deleted=False
    )

    # Change project_status from Inactive to Active
        active_status = Status.objects.filter(
            name__iexact='Active'
        ).first()

        if active_status:
            Project.objects.filter(
                id__in=restored_ids,
                project_status__name__iexact='Inactive'
            ).update(project_status=active_status)
        active_ids = list(
            Project.objects.filter(
                id__in=ids,
                is_deleted=False
            ).values_list('id', flat=True)
        )

        skipped_ids = [
            project_id for project_id in ids
            if project_id in active_ids and project_id not in restored_ids
        ]

        # Find IDs that do not exist
        existing_ids = set(
            Project.objects.filter(id__in=ids)
            .values_list('id', flat=True)
        )

        not_found_ids = [
            project_id for project_id in ids
            if project_id not in existing_ids
        ]

        # Prepare response message
        if restored_ids:
            message = f"{len(restored_ids)} project(s) restored successfully."
        elif skipped_ids and not not_found_ids:
            message = "All provided projects are already active."
        else:
            message = "No deleted projects found to restore."

        response_data = {
            "message": message,
            "restored_ids": restored_ids,
            "skipped_ids": skipped_ids
        }

        if not_found_ids:
            response_data["not_found_ids"] = not_found_ids

        return Response(
            response_data,
            status=status.HTTP_200_OK
        )

class ProjectTaskListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_queryset(self):
        return (
            ProjectTask.objects
            .select_related(
                'project',
                'project__project_type',
                'project__project_status',
                'status',
                'created_by__profile',
                'modified_by__profile',
                'assign_to__profile',
                'assign_by__profile',
            )
            .order_by('-id')
        )
    def get(self, request):
        # Check dynamic task view permission
        if not check_model_permission(
            request.user, "projecttask", "view"
        ):
            return Response(
                {"error": "You do not have permission to view tasks."},
                status=status.HTTP_403_FORBIDDEN
            )
        profile_name = (
            request.user.profile.name.strip().casefold().replace(" ", "")
            if request.user.profile else ""
        )
        allowed_profiles = [
            'superadmin',
            'admin',
            'manager',
            'teamleader',
            'developer'
        ]

        # Check GET permission
        if profile_name not in allowed_profiles:
            return Response(
                {"error": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        is_deleted = request.query_params.get(
            'is_deleted', 'false'
        ).strip().lower()

        if is_deleted == 'true':
            tasks = self.get_queryset().filter(is_deleted=True)

        elif is_deleted == 'false':
            tasks = self.get_queryset().filter(is_deleted=False)

        else:
            return Response(
                {'error': 'is_deleted must be true or false.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        tasks = get_accessible_tasks(
            request.user,
            tasks
        )
        try:
            tasks = apply_task_filters(request, tasks)
        except ValueError as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )
        # tasks = self.get_queryset()

        # tasks = get_accessible_tasks(
        #     request.user,
        #     tasks
        # )

        paginator = PageNumberPagination()

        paginated_tasks = paginator.paginate_queryset(
            tasks,
            request
        )

        serializer = ProjectTaskSerializer(
            paginated_tasks,
            many=True,
            context={'request': request}
        )

        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        # allowed_profiles = ['admin', 'superadmin', 'manager', 'teamleader']
        profile_name = (
            request.user.profile.name.strip().casefold().replace(" ", "")
            if request.user.profile else ""
        )
        # Check dynamic task create permission
        if not check_model_permission(
            request.user, "projecttask", "create"
        ):
            return Response(
                {"error": "You do not have permission to create tasks."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Check task creation permission
        # if profile_name not in allowed_profiles:
        #     return Response(
        #         {'error': 'You do not have permission to create tasks.'},
        #         status=status.HTTP_403_FORBIDDEN
        #     )
        serializer = ProjectTaskSerializer(
            data=request.data,
            context={'request': request}
        )
        if serializer.is_valid():
            project = serializer.validated_data['project']
            # Manager can create task only in their own project
            if profile_name == 'manager':
                if project.manager_id != request.user.id:
                    return Response(
                        {'error': 'You can create tasks only in your assigned projects.'},
                        status=status.HTTP_403_FORBIDDEN
                    )

            # Team Leader can create task only in mapped projects
            elif profile_name == 'teamleader':
                is_mapped = ProjectMapping.objects.filter(
                    project=project,
                    team_leaders=request.user
                ).exists()
                if not is_mapped:
                    return Response(
                        {'error': 'You can create tasks only in projects mapped to you.'},
                        status=status.HTTP_403_FORBIDDEN
                    )
            task = serializer.save(
                created_by=request.user,
                # assign_by=request.user
            )

            response_serializer = ProjectTaskSerializer(
                task,
                context={'request': request}
            )

            return Response(
                response_serializer.data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

class ProjectTaskDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def has_task_delete_permission(self, user, task):
        profile_name = (
            user.profile.name.strip().casefold().replace(" ", "")
            if user.profile else ""
        )
        # Super Admin can delete all tasks
        if profile_name == 'superadmin':
            return True
        # Admin cannot delete tasks created by Super Admin
        if profile_name == 'admin':
            creator_profile = (
                task.created_by.profile.name.strip().casefold().replace(" ", "")
                if task.created_by and task.created_by.profile
                else ""
            )
            return creator_profile != 'superadmin'

        # Manager can delete only their created tasks
        # in their managed project
        if profile_name == 'manager':
            return (
                task.created_by_id == user.id
                and task.project
                and task.project.manager_id == user.id
            )

        # Team Leader can delete only their created tasks
        # in projects mapped to them
        if profile_name == 'teamleader':
            is_creator = task.created_by_id == user.id

            is_mapped = ProjectMapping.objects.filter(
                project=task.project,
                team_leaders=user
            ).exists()
            return is_creator and is_mapped
        return False
    def get_task(self, pk, request):
        try:
            tasks = ProjectTask.objects.filter(
                is_deleted=False
            ).select_related(
                'project',
                'project__project_type',
                'project__project_status',
                'status',
                'created_by__profile',
                'modified_by__profile'
            ).select_related(
             'assign_to__profile'
            )

            tasks = get_accessible_tasks(request.user, tasks)

            return tasks.get(pk=pk)

        except ProjectTask.DoesNotExist:
            return None
   
    def get(self, request, pk):
        if not check_model_permission(request.user, "projecttask", "view"):
            return Response(
        {"error": "You do not have permission to view tasks."},
        status=status.HTTP_403_FORBIDDEN
    )
        task = self.get_task(pk,request)
        if task is None:
            return Response(
                {'error': 'Task not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ProjectTaskSerializer(
            task,
            context={'request': request}
        )
        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )
    # PUT - Complete update
    def put(self, request, pk):
        if not check_model_permission(request.user, "projecttask", "update"):
            return Response(
        {"error": "You do not have permission to update tasks."},
        status=status.HTTP_403_FORBIDDEN
    )
        task = self.get_task(pk,request)
        if task is None:
            return Response(
                {'error': 'Task not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # if not self.has_task_modify_permission(request.user, task):
        if not can_update_task(request.user, task, request.data):
            return Response(
                {'error': 'You do not have permission to update this task.'},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = ProjectTaskSerializer(
            task,
            data=request.data,
            context={'request': request}
        )
        if serializer.is_valid():

            task = serializer.save(
                modified_by=request.user
            )

            response_serializer = ProjectTaskSerializer(
                task,
                context={'request': request}
            )

            return Response(
                response_serializer.data,
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    def patch(self, request, pk):
        # Check dynamic task permission
        if request.data.get('action') == 'delete':
            if not check_model_permission(
                request.user, "projecttask", "delete"
            ):
                return Response(
                    {"error": "You do not have permission to delete tasks."},
                    status=status.HTTP_403_FORBIDDEN
                )
        else:
            if not check_model_permission(
                request.user, "projecttask", "update"
            ):
                return Response(
                    {"error": "You do not have permission to update tasks."},
                    status=status.HTTP_403_FORBIDDEN
                )

        try:
            task = ProjectTask.objects.get(
                pk=pk,
                is_deleted=False
            )
        except ProjectTask.DoesNotExist:
            return Response(
                {'error': 'Task not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # PATCH soft delete
        if request.data.get('action') == 'delete':
            if not self.has_task_delete_permission(request.user, task):
                return Response(
                    {'error': 'You do not have permission to delete this task.'},
                    status=status.HTTP_403_FORBIDDEN
                )

            task.is_deleted = True
            task.modified_by = request.user
            task.save(
                update_fields=['is_deleted', 'modified_by', 'modified_at']
            )

            return Response(
                {'message': 'Task deleted successfully.'},
                status=status.HTTP_200_OK
            )

        # PATCH normal partial update
        if not can_update_task(request.user, task, request.data):
            return Response(
                {'error': "You don't have permission to update this task."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = ProjectTaskSerializer(
            task,
            data=request.data,
            partial=True,
            context={'request': request}
        )

        if serializer.is_valid():
            task = serializer.save(modified_by=request.user)

            response_serializer = ProjectTaskSerializer(
                task,
                context={'request': request}
            )

            return Response(
                response_serializer.data,
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    

    # def patch(self, request, pk):
    #     # if request.data.get('action') == 'delete':
    #     #     check_model_permission(request.user, "project_task", "delete")
    #     # else:
    #     #     check_model_permission(request.user, "project_task", "update")
    #     try:
    #         task = ProjectTask.objects.get(
    #             pk=pk,
    #             is_deleted=False
    #         )
    #     except ProjectTask.DoesNotExist:
    #         return Response(
    #             {'error': 'Task not found.'},
    #             status=status.HTTP_404_NOT_FOUND
    #         )
     
    #     # if not request.data:
    #     if request.data.get('action') == 'delete':
    #         if not self.has_task_delete_permission(request.user, task):
    #             return Response(
    #                 {'error': 'You do not have permission to delete this task.'},
    #                 status=status.HTTP_403_FORBIDDEN
    #             )
    #         task.is_deleted = True
    #         task.modified_by = request.user
    #         task.save(
    #             update_fields=['is_deleted', 'modified_by', 'modified_at']
    #         )
    #         return Response(
    #             {'message': 'Task deleted successfully.'},
    #             status=status.HTTP_200_OK
    #         )
    #     # PATCH with content - Normal Partial Update
    #     # if not self.has_task_modify_permission(request.user, task):
    #     if not can_update_task(request.user, task, request.data):
    #         return Response(
    #             {'error': "You don't have permission to update this task."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )
    #     serializer = ProjectTaskSerializer(
    #         task,
    #         data=request.data,
    #         partial=True,
    #         context={'request': request}
    #     )
    #     if serializer.is_valid():
    #         task = serializer.save(modified_by=request.user)
    #         response_serializer = ProjectTaskSerializer(
    #             task,
    #             context={'request': request}
    #         )
    #         return Response(
    #             response_serializer.data,
    #             status=status.HTTP_200_OK
    #         )
    #     return Response(
    #         serializer.errors,
    #         status=status.HTTP_400_BAD_REQUEST
    #     )


class RestoreTaskAPI(APIView):
    permission_classes = [IsAuthenticated]
    def patch(self, request, ids=None):
        # Only Admin and Super Admin can restore tasks
        if not is_admin_or_super_admin(request.user):
            return Response(
                {"error": "You do not have permission to restore tasks."},
                status=status.HTTP_403_FORBIDDEN
            )
        # Get IDs from URL or request body
        if ids is not None:
            ids = ids.split(',')
        else:
            ids = request.data.get('ids', [])
        # Validate IDs
        if not isinstance(ids, list):
            return Response(
                {"error": "Please provide IDs as a list."},
                status=status.HTTP_400_BAD_REQUEST
            )
        if not ids:
            return Response(
                {"error": "Please provide at least one task ID."},
                status=status.HTTP_400_BAD_REQUEST
            )
        try:
            ids = list(dict.fromkeys(int(task_id) for task_id in ids))
        except (ValueError, TypeError):
            return Response(
                {"error": "All IDs must be valid integers."},
                status=status.HTTP_400_BAD_REQUEST
            )
        # Find deleted tasks
        deleted_tasks = ProjectTask.objects.filter(
            id__in=ids,
            is_deleted=True
        )
        restored_ids = list(
            deleted_tasks.values_list('id', flat=True)
        )
        # Restore deleted tasks
        deleted_tasks.update(is_deleted=False)

        # Find already active tasks
        active_ids = list(
            ProjectTask.objects.filter(
                id__in=ids,
                is_deleted=False
            ).values_list('id', flat=True)
        )

        skipped_ids = [
            task_id for task_id in ids
            if task_id in active_ids and task_id not in restored_ids
        ]

        # Find IDs that do not exist
        existing_ids = set(
            ProjectTask.objects.filter(id__in=ids)
            .values_list('id', flat=True)
        )

        not_found_ids = [
            task_id for task_id in ids
            if task_id not in existing_ids
        ]

        # Prepare response message
        if restored_ids:
            message = f"{len(restored_ids)} task(s) restored successfully."
        elif skipped_ids and not not_found_ids:
            message = "All provided tasks are already active."
        else:
            message = "No deleted tasks found to restore."

        response_data = {
            "message": message,
            "restored_ids": restored_ids,
            "skipped_ids": skipped_ids
        }

        if not_found_ids:
            response_data["not_found_ids"] = not_found_ids

        return Response(
            response_data,
            status=status.HTTP_200_OK
        )

class ProjectPercentageAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, project_id):
        project = get_object_or_404(
            Project,
            id=project_id,
            is_deleted=False
        )
        completed_tasks = ProjectTask.objects.filter(
            project=project,
            status__name='Completed',
            is_deleted=False
        ).count()
        total_tasks = ProjectTask.objects.filter(
            project=project,
            is_deleted=False
        ).count()
        percentage = round(
            (completed_tasks / total_tasks) * 100, 2
        ) if total_tasks else 0
        return Response(
            {
                'total_tasks': total_tasks,
                'completed_tasks': completed_tasks,
                'completion_percentage': percentage
            },
            status=status.HTTP_200_OK
        )

def can_access_task_comments(user, task=None, subtask=None):
    profile_name = (
        user.profile.name.strip().casefold()
        if user.profile else ""
    )

    # Super Admin and Admin can comment on all
    if profile_name in ['super admin', 'admin']:
        return True

    # Check Task permission
    if task:
        if task.created_by_id == user.id:
            return True

        if task.assign_to_id == user.id:
            return True

    # Check Subtask permission
    if subtask:
        if subtask.created_by_id == user.id:
            return True

        if subtask.assign_to_id == user.id:
            return True

        # Parent Task permission
        if subtask.task.created_by_id == user.id:
            return True

        if subtask.task.assign_to_id == user.id:
            return True

    return False

def get_accessible_task_comments(user, queryset):
    profile_name = (
        user.profile.name.strip().casefold()
        if user.profile else ""
    )

    # Super Admin can see all comments
    if profile_name == 'super admin':
        return queryset

    # Admin cannot see Super Admin's comments
    if profile_name == 'admin':
        return queryset.exclude(
            created_by__profile__name__iexact='Super Admin'
        )
    # if profile_name == 'admin':
    #     return queryset.exclude(
    #         user__profile__name__iexact='Super Admin'
    #     )

    # Other users can see comments on tasks or subtasks
    # created by them or assigned to them
    return queryset.filter(
        Q(task__created_by=user) |
        Q(task__assign_to=user) |
        Q(subtask__created_by=user) |
        Q(subtask__assign_to=user) |
        Q(subtask__task__created_by=user) |
        Q(subtask__task__assign_to=user)
    ).distinct()

def can_update_task_comment(user, comment):
    return comment.created_by_id == user.id

def can_delete_task_comment(user, comment):
    profile_name = (
        user.profile.name.strip().casefold()
        if user.profile else ""
    )

    if profile_name == 'super admin':
        # Super Admin can delete all comments
        return True

    if profile_name == 'admin':
        # Admin cannot delete Super Admin's comments
        return (
            comment.created_by is None or
            comment.created_by.profile is None or
            comment.created_by.profile.name.strip().casefold()
            != 'super admin'
        )

    # Other users can only delete their own comments
    return comment.created_by_id == user.id

# def can_delete_task_comment(user, comment):
#     profile_name = (
#         user.profile.name.strip().casefold()
#         if user.profile else ""
#     )
#     if profile_name == 'super admin': # super admin can delete all comments
#         return True
#     if profile_name == 'admin': # admin can not delete super admin's comment
#         return (
#             comment.user is None or
#             comment.user.profile is None or
#             comment.user.profile.name.strip().casefold()
#             != 'super admin'
#         )
#     return comment.user_id == user.id # other user can only delete their own comments

class TaskCommentListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_queryset(self):
        return (
            TaskComment.objects
            .filter(
                Q(task__is_deleted=False) |
                Q(subtask__is_deleted=False)
            )
            .select_related(
                'task',
                'task__created_by',
                'task__assign_to',
                'subtask',
                'subtask__task',
                'subtask__created_by',
                'subtask__assign_to',
                'created_by',
                'created_by__profile',
                'modified_by',
                'modified_by__profile'
            )
            .order_by('-id')
        )

    def get(self, request):
        if not check_model_permission(
            request.user, "projecttask", "view"
        ):
            return Response(
                {"error": "You do not have permission to view task comments."},
                status=status.HTTP_403_FORBIDDEN
            )

        comments = self.get_queryset()
        # Apply comment access permissions
        comments = get_accessible_task_comments(
            request.user,
            comments
        )
        task_id = request.query_params.get('task_id')
        if task_id:
            comments = comments.filter(task_id=task_id)
        paginator = PageNumberPagination()
        paginated_comments = paginator.paginate_queryset(
            comments,
            request
        )
        serializer = TaskCommentSerializer(
            paginated_comments,
            many=True,
            context={'request': request}
        )
        return paginator.get_paginated_response(serializer.data)

    def post(self, request):
        if not check_model_permission(
            request.user, "projecttask", "create"
        ):
            return Response(
                {"error": "You do not have permission to create task comments."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = TaskCommentSerializer(
            data=request.data,
            context={'request': request}
        )

        if serializer.is_valid():
            task = serializer.validated_data.get('task')
            subtask = serializer.validated_data.get('subtask')

            # Check permission for Task and/or Subtask
            if not can_access_task_comments(
                request.user,
                task=task,
                subtask=subtask
            ):
                return Response(
                    {
                        'error': 'You do not have permission to comment on this task or subtask.'
                    },
                    status=status.HTTP_403_FORBIDDEN
                )

            comment = serializer.save(created_by=request.user)

            response_serializer = TaskCommentSerializer(
                comment,
                context={'request': request}
            )

            return Response(
                response_serializer.data,
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
    
class TaskCommentDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_object(self, pk, request):
        comments = TaskComment.objects.select_related(
            'task',
            'task__created_by',
            'task__assign_to',
            'subtask',
            'subtask__task',
            'subtask__created_by',
            'subtask__assign_to',
            'created_by',
            'created_by__profile',
            'modified_by',
            'modified_by__profile'
           
        ).filter(
            Q(task__is_deleted=False) |
            Q(subtask__is_deleted=False)
        )

        comments = get_accessible_task_comments(
            request.user,
            comments
        )

        return get_object_or_404(comments, pk=pk)

    def get(self, request, pk):
        if not check_model_permission(
            request.user, "projecttask", "view"
        ):
            return Response(
                {"error": "You do not have permission to view task comments."},
                status=status.HTTP_403_FORBIDDEN
            )
        comment = self.get_object(pk, request)
        if not can_access_task_comments(
            request.user,
            task=comment.task,
            subtask=comment.subtask
        ):
            return Response(
                {'error': 'You do not have permission to view this comment.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = TaskCommentSerializer(
            comment,
            context={'request': request}
        )

        return Response(
            serializer.data,
            status=status.HTTP_200_OK
        )
 
    def put(self, request, pk):
        if not check_model_permission(
            request.user, "projecttask", "update"
        ):
            return Response(
                {"error": "You do not have permission to update task comments."},
                status=status.HTTP_403_FORBIDDEN
            )
        comment = self.get_object(pk,request)
        if not can_update_task_comment(request.user, comment):
            return Response(
                {'error': 'You can only update your own comments.'},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = TaskCommentSerializer(comment,data=request.data,context={'request': request})
        if serializer.is_valid():
            serializer.save(modified_by=request.user)
            return Response(
                serializer.data,
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
    def patch(self, request, pk):
        if not check_model_permission(
            request.user, "projecttask", "update"
        ):
            return Response(
                {"error": "You do not have permission to update task comments."},
                status=status.HTTP_403_FORBIDDEN
            )
        comment = self.get_object(pk,request)
        if not can_update_task_comment(request.user, comment):
            return Response(
                {'error': 'You can only update your own comments.'},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = TaskCommentSerializer(comment,data=request.data,partial=True,
            context={'request': request})

        if serializer.is_valid():
            serializer.save(modified_by=request.user)

            return Response(
                serializer.data,
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    def delete(self, request, pk):
        if not check_model_permission(
            request.user, "projecttask", "delete"
        ):
            return Response(
                {"error": "You do not have permission to delete task comments."},
                status=status.HTTP_403_FORBIDDEN
            )
        comment = self.get_object(pk,request)
        if not can_delete_task_comment(request.user, comment):
            return Response(
                {'error': 'You do not have permission to delete this comment.'},
                status=status.HTTP_403_FORBIDDEN
            )
        comment.delete()
        return Response(
            {"message": "Task comment deleted successfully."},
            status=status.HTTP_200_OK
        )



class ProjectSubTaskListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    def get_queryset(self):
        return (
            ProjectSubTask.objects
            # .filter(is_deleted=False)
            .select_related(
                'task',
                'task__project',
                'status',
                'assign_to__profile',
                'assign_by__profile',
                'created_by__profile',
                'modified_by__profile'
            )
            .prefetch_related('comments')
            .order_by('-id')
        )

    # GET: SubTask list
    def get(self, request):
        # Check dynamic SubTask view permission
        if not check_model_permission(
            request.user, "projecttask", "view"
        ):
            return Response(
                {"error": "You do not have permission to view SubTasks."},
                status=status.HTTP_403_FORBIDDEN
            )

        # profile_name = self.get_profile_name(request.user)
        # allowed_profiles = [
        #     'superadmin',
        #     'admin',
        #     'manager',
        #     'teamleader',
        #     'developer'
        # ]

        # if profile_name not in allowed_profiles:
        #     return Response(
        #         {"error": "You do not have permission for this."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )
        is_deleted = request.query_params.get(
            'is_deleted', 'false'
        ).strip().lower()

        if is_deleted == 'true':
            subtasks = self.get_queryset().filter(is_deleted=True)

        elif is_deleted == 'false':
            subtasks = self.get_queryset().filter(is_deleted=False)

        else:
            return Response(
                {'error': 'is_deleted must be true or false.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        subtasks = get_accessible_subtasks(
            request.user,
            subtasks
        )
        # subtasks = get_accessible_subtasks(
        #     request.user,
        #     self.get_queryset()
        # )

        paginator = PageNumberPagination()
        paginated_subtasks = paginator.paginate_queryset(
            subtasks,
            request
        )

        serializer = ProjectSubTaskSerializer(
            paginated_subtasks,
            many=True,
            context={'request': request}
        )

        return paginator.get_paginated_response(serializer.data)

    # POST: Create SubTask
    def post(self, request):
        profile_name = self.get_profile_name(request.user)
        # Check dynamic SubTask create permission
        if not check_model_permission(
            request.user, "projecttask", "create"
        ):
            return Response(
                {"error": "You do not have permission to create SubTasks."},
                status=status.HTTP_403_FORBIDDEN
            )
        # profile_name = self.get_profile_name(request.user)
        # allowed_profiles = [
        #     'superadmin',
        #     'admin',
        #     'manager',
        #     'teamleader'
        # ]

        # if profile_name not in allowed_profiles:
        #     return Response(
        #         {"error": "You do not have permission to create a SubTask."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        task_id = request.data.get('task')

        try:
            task = ProjectTask.objects.select_related(
                'project'
            ).get(
                id=task_id,
                is_deleted=False
            )
        except (ProjectTask.DoesNotExist, ValueError, TypeError):
            return Response(
                {"error": "Please provide a valid task ID."},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not task.project:
            return Response(
                {"error": "SubTask cannot be created for a task without a project."},
                status=status.HTTP_400_BAD_REQUEST
            )
        # Team Leader can create SubTask only in currently mapped projects
        if profile_name == 'teamleader':
            is_mapped = ProjectMapping.objects.filter(
                project=task.project,
                team_leaders=request.user
            ).exists()

            if not is_mapped:
                return Response(
                    {
                        "error": "You can create SubTasks only in projects mapped to you."
                    },
                    status=status.HTTP_403_FORBIDDEN
                )
        serializer = ProjectSubTaskSerializer(
            data=request.data,
            context={'request': request}
        )

        if serializer.is_valid():
            serializer.save(
                created_by=request.user
                
            )

            return Response(
                {
                    "message": "SubTask created successfully.",
                    "data": serializer.data
                },
                status=status.HTTP_201_CREATED
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

class ProjectSubTaskDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    def get_subtask(self, pk, request):
        queryset = ProjectSubTask.objects.filter(
            is_deleted=False
        ).select_related(
            'task',
            'task__project',
            'status',
            'assign_to__profile',
            'assign_by__profile',
            'created_by__profile',
            'modified_by__profile'
        )

        # Check whether SubTask exists
        subtask = queryset.filter(id=pk).first()

        if not subtask:
            return None

        # Check user access
        accessible_subtasks = get_accessible_subtasks(
            request.user,
            queryset
        )

        if not accessible_subtasks.filter(id=pk).exists():
            return "permission_denied"

        return subtask

    # GET: Retrieve single SubTask
    def get(self, request, pk):
        if not check_model_permission(
            request.user, "projecttask", "view"
        ):
            return Response(
                {"error": "You do not have permission to view SubTasks."},
                status=status.HTTP_403_FORBIDDEN
            )

        subtask = self.get_subtask(pk, request)

        if subtask is None:
            return Response(
                {"error": "SubTask not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        if subtask == "permission_denied":
            return Response(
                {"error": "You do not have permission to view this SubTask."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = ProjectSubTaskSerializer(
            subtask,
            context={'request': request}
        )
        return Response(
            {
                "message": "SubTask retrieved successfully.",
                "data": serializer.data
            },
            status=status.HTTP_200_OK
        )
    # def get(self, request, pk):
    #     if not check_model_permission(request.user, "projecttask", "view"):
    
    #         return Response(
    #             {"error": "You do not have permission to view SubTasks."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )
    #     subtask = self.get_subtask(pk, request)

    #     if not subtask:
    #         return Response(
    #             {"error": "SubTask not found or you do not have permission to view it."},
    #             status=status.HTTP_404_NOT_FOUND
    #         )

    #     serializer = ProjectSubTaskSerializer(
    #         subtask,
    #         context={'request': request}
    #     )

    #     return Response(
    #         {
    #             "message": "SubTask retrieved successfully.",
    #             "data": serializer.data
    #         },
    #         status=status.HTTP_200_OK
    #     )

    # # Permission to update
    # def has_modify_permission(self, user, subtask):
    #     profile_name = self.get_profile_name(user)

    #     if profile_name == 'superadmin':
    #         return True

    #     if profile_name == 'admin':
    #         return not (
    #             subtask.created_by
    #             and self.get_profile_name(subtask.created_by) == 'superadmin'
    #         )

    #     if profile_name in ['manager', 'teamleader']:
    #         return subtask.created_by_id == user.id

    #     if profile_name == 'developer':
    #         return subtask.assign_to_id == user.id

    #     return False

    # Permission to delete
    # def has_delete_permission(self, user, subtask):
    #     profile_name = self.get_profile_name(user)

    #     if profile_name == 'superadmin':
    #         return True

    #     if profile_name == 'admin':
    #         return not (
    #             subtask.created_by
    #             and self.get_profile_name(subtask.created_by) == 'superadmin'
    #         )

    #     if profile_name in ['manager', 'teamleader']:
    #         return subtask.created_by_id == user.id

    #     return False

    # PUT: Full update
    def put(self, request, pk):
        if not check_model_permission(request.user, "projecttask", "update"):
            return Response(
                {"error": "You do not have permission to update SubTasks."},
                status=status.HTTP_403_FORBIDDEN
            )
        subtask = self.get_subtask(pk, request)
        if subtask is None:
            return Response(
                {"error": "SubTask not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        if subtask == "permission_denied":
            return Response(
                {"error": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        # if not subtask:
        #     return Response(
        #         {"error": "SubTask not found."},
        #         status=status.HTTP_404_NOT_FOUND
        #     )

        if not has_modify_subtask_permission(request.user, subtask, request.data):
            return Response(
                {"error": "You do not have permission to update this SubTask."},
                status=status.HTTP_403_FORBIDDEN
                )

        # if self.get_profile_name(request.user) == 'developer':
        #     return Response(
        #         {"error": "You do not have permission to update this SubTask."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        serializer = ProjectSubTaskSerializer(
            subtask,
            data=request.data,
            context={'request': request}
        )

        if serializer.is_valid():
            serializer.save(modified_by=request.user)

            return Response(
                {
                    "message": "SubTask updated successfully.",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

    def patch(self, request, pk):
        # Check dynamic SubTask permission
        if request.data.get('action') == 'delete':
            if not check_model_permission(
                request.user, "projecttask", "delete"
            ):
                return Response(
                    {"error": "You do not have permission to delete SubTasks."},
                    status=status.HTTP_403_FORBIDDEN
                )
        else:
            if not check_model_permission(
                request.user, "projecttask", "update"
            ):
                return Response(
                    {"error": "You do not have permission to update SubTasks."},
                    status=status.HTTP_403_FORBIDDEN
                )

        subtask = self.get_subtask(pk, request)

        if subtask is None:
            return Response(
                {"error": "SubTask not found."},
                status=status.HTTP_404_NOT_FOUND
            )

        if subtask == "permission_denied":
            return Response(
                {"error": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        profile_name = self.get_profile_name(request.user)

        # Soft delete
        if request.data.get('action') == 'delete':

            if not has_delete_subtask_permission(request.user, subtask):
                return Response(
                    {"error": "You do not have permission to delete this SubTask."},
                    status=status.HTTP_403_FORBIDDEN
                )

            subtask.is_deleted = True
            subtask.modified_by = request.user
            subtask.save(
                update_fields=['is_deleted', 'modified_by', 'modified_at']
            )

            return Response(
                {"message": "SubTask deleted successfully."},
                status=status.HTTP_200_OK
            )

        # Normal partial update
        if not has_modify_subtask_permission(
            request.user, subtask, request.data
        ):
            return Response(
                {"error": "You do not have permission to update this SubTask."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Developer can update only status
        if profile_name == 'developer':

            if not request.data:
                return Response(
                    {"error": "Please provide status to update."},
                    status=status.HTTP_400_BAD_REQUEST
                )

            if set(request.data.keys()) != {'status'}:
                return Response(
                    {"error": "Developer can update only SubTask status."},
                    status=status.HTTP_403_FORBIDDEN
                )

        serializer = ProjectSubTaskSerializer(
            subtask,
            data=request.data,
            partial=True,
            context={'request': request}
        )

        if serializer.is_valid():
            serializer.save(modified_by=request.user)

            return Response(
                {
                    "message": "SubTask updated successfully.",
                    "data": serializer.data
                },
                status=status.HTTP_200_OK
            )

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
    

    # PATCH: Partial update / Soft delete
    # def patch(self, request, pk):
    #     # if request.data.get('action') == 'delete':
    #     #     check_model_permission(request.user, "project_subtask", "delete")
    #     # else:
    #     #     check_model_permission(request.user, "project_subtask", "update")
    #     subtask = self.get_subtask(pk, request) 
    #     if subtask is None:
    #         return Response(
    #             {"error": "SubTask not found."},
    #             status=status.HTTP_404_NOT_FOUND
    #         )

    #     if subtask == "permission_denied":
    #         return Response(
    #             {"error": "You do not have permission for this."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     # if not subtask:
    #     #     return Response(
    #     #         {"error": f"SubTask with ID {pk} not found."},
    #     #         status=status.HTTP_404_NOT_FOUND
    #     #     )

    #     profile_name = self.get_profile_name(request.user)

    #     # Soft delete
    #     if request.data.get('action') == 'delete':
    #         if not has_delete_subtask_permission(request.user, subtask):
    #             return Response(
    #                 {"error": "You do not have permission to delete this SubTask."},
    #                 status=status.HTTP_403_FORBIDDEN
    #             )

    #         subtask.is_deleted = True
    #         subtask.modified_by = request.user
    #         subtask.save(update_fields=['is_deleted', 'modified_by', 'modified_at'])

    #         return Response(
    #             {"message": "SubTask deleted successfully."},
    #             status=status.HTTP_200_OK
    #         )

    #     # if not self.has_modify_permission(request.user, subtask):
    #     if not has_modify_subtask_permission(
    #         request.user, subtask, request.data):
    #         return Response(
    #             {"error": "You do not have permission to update this SubTask."},
    #             status=status.HTTP_403_FORBIDDEN
    #         )

    #     # Developer can update only status
    #     if profile_name == 'developer':
    #         if not request.data:
    #             return Response(
    #                 {"error": "Please provide status to update."},
    #                 status=status.HTTP_400_BAD_REQUEST
    #             )

    #         if set(request.data.keys()) != {'status'}:
    #             return Response(
    #                 {"error": "Developer can update only SubTask status."},
    #                 status=status.HTTP_403_FORBIDDEN
    #             )

    #     serializer = ProjectSubTaskSerializer(
    #         subtask,
    #         data=request.data,
    #         partial=True,
    #         context={'request': request}
    #     )

    #     if serializer.is_valid():
    #         serializer.save(modified_by=request.user)

    #         return Response(
    #             {
    #                 "message": "SubTask updated successfully.",
    #                 "data": serializer.data
    #             },
    #             status=status.HTTP_200_OK
    #         )

    #     return Response(
    #         serializer.errors,
    #         status=status.HTTP_400_BAD_REQUEST
    #     )


class StatusListCreateView(generics.ListCreateAPIView):
    queryset = Status.objects.all().order_by('id')
    serializer_class = StatusSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # GET
    def get_queryset(self):
        profile_name = self.get_profile_name(self.request.user)
        queryset = Status.objects.all().order_by('id')
        if profile_name in ['admin', 'superadmin']:
            return queryset

        # if profile_name == 'superadmin':
        #     return queryset

        # if profile_name == 'admin':
        #     return queryset.exclude(
        #         created_by__profile__name__iexact='Super Admin'
        #     )

        if profile_name == 'manager':
            return queryset.filter(created_by=self.request.user)

        return Status.objects.none()

    def list(self, request, *args, **kwargs):
        if not check_model_permission(
            request.user, "status", "view"
        ):
            return Response(
                {"error": "You do not have permission to view statuses."},
                status=status.HTTP_403_FORBIDDEN
            )
        return super().list(request, *args, **kwargs)

    # def list(self, request, *args, **kwargs):
    #     check_model_permission(
    #     request.user, "status", "view"
    # )
        # profile_name = self.get_profile_name(request.user)

        # if profile_name not in ['admin', 'superadmin', 'manager']:
        #     return Response(
        #         {"message": "You do not have permission for this."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        # return super().list(request, *args, **kwargs)

    # POST
    def create(self, request, *args, **kwargs):
        if not check_model_permission(
            request.user, "status", "create"
        ):
            return Response(
                {"error": "You do not have permission to create statuses."},
                status=status.HTTP_403_FORBIDDEN
            )
        return super().create(request, *args, **kwargs)
    # def create(self, request, *args, **kwargs):
    #     check_model_permission(
    #     request.user, "status", "create"
    # )
        # profile_name = self.get_profile_name(request.user)

        # if profile_name not in ['admin', 'superadmin', 'manager']:
        #     return Response(
        #         {"message": "You do not have permission for this."},
        #         status=status.HTTP_403_FORBIDDEN
        #     )

        # return super().create(request, *args, **kwargs)

    # def perform_create(self, serializer):
    #     serializer.save(created_by=self.request.user)
    def perform_create(self, serializer):
        profile_name = self.get_profile_name(self.request.user)
        serializer.save(
            created_by=self.request.user,
            is_default=profile_name in ['admin', 'superadmin']
        )


class StatusDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Status.objects.all()
    serializer_class = StatusSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # Common permission check
    def check_status_permission(self, request, status_obj, action):

        logged_in_profile = self.get_profile_name(request.user)

        creator_profile = (
            self.get_profile_name(status_obj.created_by)
            if status_obj.created_by else ""
        )

        # GET
        if action == "retrieve":

            if logged_in_profile == "superadmin":
                return None

            if logged_in_profile == "admin":
                if creator_profile == "superadmin":
                    return Response(
                        {"message": "You do not have permission for this."},
                        status=status.HTTP_403_FORBIDDEN
                    )
                return None

            if logged_in_profile == "manager":
                if status_obj.created_by_id == request.user.id:
                    return None

            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Only Super Admin, Admin and Manager can update/delete
        if logged_in_profile not in ['superadmin', 'admin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Default records cannot be updated or deleted
        if status_obj.is_default:
            message = (
                "This is default status. It cannot be updated."
                if action == "update"
                else "This is default status. It cannot be deleted."
            )

            return Response(
                {"message": message},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Super Admin can update/delete all non-default records
        if logged_in_profile == "superadmin":
            return None

        # Admin cannot update/delete Super Admin-created records
        if logged_in_profile == "admin":
            if creator_profile == "superadmin":
                return Response(
                    {"message": "You do not have permission for this."},
                    status=status.HTTP_403_FORBIDDEN
                )
            return None

        # Manager can update/delete only own-created records
        if logged_in_profile == "manager":
            if status_obj.created_by_id == request.user.id:
                return None

        return Response(
            {"message": "You do not have permission for this."},
            status=status.HTTP_403_FORBIDDEN
        )

    # GET single
    def retrieve(self, request, *args, **kwargs):
        if not check_model_permission(
            request.user, "status", "view"
        ):
            return Response(
            {"error": "You do not have permission to view statuses."},
            status=status.HTTP_403_FORBIDDEN
        )
        status_obj = self.get_object()
        response = self.check_status_permission(
            request, status_obj, "retrieve"
        )
        if response:
            return response
        return super().retrieve(request, *args, **kwargs)

    # PUT
    def update(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "status", "update"
    ):
            return Response(
            {"error": "You do not have permission to update statuses."},
            status=status.HTTP_403_FORBIDDEN
        )
        status_obj = self.get_object()
        response = self.check_status_permission(
            request, status_obj, "update"
        )

        if response:
            return response

        return super().update(request, *args, **kwargs)

    # PATCH
    def partial_update(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "status", "update"
    ):
            return Response(
            {"error": "You do not have permission to update statuses."},
            status=status.HTTP_403_FORBIDDEN
        )
        status_obj = self.get_object()
        response = self.check_status_permission(
            request, status_obj, "update"
        )
        if response:
            return response

        return super().partial_update(request, *args, **kwargs)

    # DELETE
    def destroy(self, request, *args, **kwargs):
        if not check_model_permission(
        request.user, "status", "delete"
    ):
            return Response(
            {"error": "You do not have permission to delete statuses."},
            status=status.HTTP_403_FORBIDDEN
        )
        status_obj = self.get_object()
        response = self.check_status_permission(
            request, status_obj, "delete"
        )
        if response:
            return response

        status_obj.delete()

        return Response(
            {"message": "Status deleted successfully."},
            status=status.HTTP_200_OK
        )

    # def perform_update(self, serializer):
    #     serializer.save(modified_by=self.request.user)


class MetaDataAPI(APIView):
    permission_classes = [IsAuthenticated]
    SECTIONS = {
        "user": ("Profile", Profile, ["id", "name", "is_default"]),
        "project_type": ("Project Type", ProjectType, ["id", "name", "is_default"]),
        "project": ("Project Status", Status, ["id", "name", "is_default"]),
        "task": ("Task Status", Status, ["id", "name", "is_default"]),
        "subtask": ("SubTask Status", Status, ["id", "name", "is_default"]),#if i have to add new model in this then i can add hare 
    }
    def get(self, request):
        if not is_admin_or_super_admin(request.user):
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        name_param = request.query_params.get('name', '').strip().lower()
        if name_param:
            requested = [n.strip() for n in name_param.split(',') if n.strip()]
            invalid = [n for n in requested if n not in self.SECTIONS]
            if invalid:
                return Response(
                    {
                        "error": f"Invalid name: {', '.join(invalid)}.",
                        # "allowed_names": list(self.SECTIONS.keys())
                    },
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            requested = list(self.SECTIONS.keys())
        response_data = {}
        for key in requested:
            title, model, fields = self.SECTIONS[key]
            queryset = model.objects.all()
            if model is not Profile:
                queryset = queryset.order_by('id')
            items = list(queryset.values(*fields))
            response_data[key] = {"name": title,"total_count": len(items), "items": items, }       
        return Response(response_data)

class AllPermissionsAPIView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request):
        # Fetch actual Django permissions
        permissions = Permission.objects.filter(
            content_type__app_label='users'
        ).select_related(
            'content_type'
        ).order_by(
            'content_type__model',
            'codename'
        )
        action_mapping = {
            'add_': 'create',
            'change_': 'update',
            'delete_': 'delete',
            'view_': 'view',
        }
        hidden_models = {
            'projectattachment',
            'projecttype',
            'projectstatus',
            'taskstatus',
            'status',
            'communication',
            'contactinfo',
            'useraddress',
        }
        model_data = {}
        for permission in permissions:
            model_name = permission.content_type.model
            if model_name in hidden_models:
                continue
            action = 'custom'
            for prefix, action_name in action_mapping.items():
                if permission.codename.startswith(prefix):
                    action = action_name
                    break

            if model_name not in model_data:
                model_data[model_name] = []
                #    { 'model': model_name,
                #     'permissions': []
                # }
            model_data[model_name].append({
                # 'id': permission.id,
                # 'codename': permission.codename,
                # 'name': permission.name,
                # 'action': action
                
                'id': permission.id,
                'label': permission.name,
                'codename': permission.codename,
                # 'content_type_id': permission.content_type_id,
            
            })
        # data = dict(sorted(model_data.items()))
                # Custom model order
        model_order = [
            'user',
            'profile',
            'client',
            'project',
            'projecttask',
            'taskcomment',
            'projectsubtask',
        ]

        # First show models in custom order
        data = {}

        for model_name in model_order:
            if model_name in model_data:
                data[model_name] = model_data[model_name]

        # Remaining models will come alphabetically
        remaining_models = sorted(
            set(model_data.keys()) - set(model_order)
        )

        for model_name in remaining_models:
            data[model_name] = model_data[model_name]
        # data = sorted(
        #     model_data.values(),
        #     key=lambda item: item['model']
        # )
        return Response(
            {
                # 'success': True,
                # 'message': 'Permissions fetched successfully.',
                'data': data
            },
            status=status.HTTP_200_OK
        )
























































































    


















