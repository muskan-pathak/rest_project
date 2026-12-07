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
from .models import User, Client, Project, ProjectAttachment, Profile,ProjectTask,TaskComment,ProjectType,ProjectStatus,TaskStatus,ProjectMapping,ProjectSubTask
from .serializers import (UserSerializer,ClientSerializer,LoginSerializer,SendOTPSerializer,VerifyOTPSerializer,
ForgotPasswordSerializer,ResetPasswordSerializer,ProjectSerializer,ProjectAttachmentSerializer,ProfileSerializer,ProjectTaskSerializer,TaskCommentSerializer,ProjectTypeSerializer,ProjectStatusSerializer,TaskStatusSerializer,ProjectMappingSerializer,ProjectSubTaskSerializer)
from .utils import validate_user_otp, send_limited_otp,can_update_project,is_admin_or_super_admin,is_super_admin,is_admin,exclude_super_admin_created,get_accessible_subtasks
import logging

# def is_admin_or_super_admin(user):
#     return (
#         user.profile is not None
#         and user.profile.name.strip().casefold()
#         in ['admin', 'super admin']
#     )
# def is_super_admin(user):
#     return (
#         user.profile is not None
#         and user.profile.name.strip().casefold() == 'super admin'
#     )

# def is_admin(user):
#     return (
#         user.profile is not None
#         and user.profile.name.strip().casefold() == 'admin'
#     )

# def exclude_super_admin_created(queryset, field='created_by'):
#     return queryset.filter(
#         Q(**{f'{field}__isnull': True}) |
#         Q(**{f'{field}__profile__isnull': True}) |
#         ~Q(**{f'{field}__profile__name__iexact': 'Super Admin'})
#     )

def get_accessible_projects(user, queryset):
    profile_name = (
        user.profile.name.strip().casefold()
        if user.profile else ""
    )
    if profile_name == 'super admin': # super admin can see all projects
        return queryset
    if profile_name == 'admin': # admin cannot see projects created by super admin
        return exclude_super_admin_created(queryset)
    if profile_name == 'client': # client can see only their projects
        return queryset.filter(client_user=user)
    if profile_name == 'manager': # manager can see project assign to them 
        return queryset.filter(manager=user)
    if profile_name == 'teamleader':
        return queryset.filter(
            Q(created_by=user) |
            Q(manager=user) |
            Q(project_mappings__team_leaders=user)
        ).distinct()
    if profile_name == 'developer':
        return queryset.filter(
            project_mappings__developers=user
        ).distinct()
    return queryset.none()
   

def get_accessible_tasks(user, queryset):
    profile_name = (
        user.profile.name.strip().casefold().replace(" ", "")
        if user.profile else ""
    )
    if profile_name == 'superadmin':
        return queryset
    if profile_name == 'admin':
        return queryset
    if profile_name == 'manager':
        return queryset.filter(
            Q(created_by=user) |
            Q(assign_to=user)
        ).distinct()
    if profile_name == 'teamleader':
        return queryset.filter(
            Q(created_by=user) |
            Q(assign_to=user)
        ).distinct()
    if profile_name == 'developer':
        return queryset.filter(
            assign_to=user
        ).distinct()

    return queryset.none()





class UserListCreateAPI(APIView): # this is for creating users and listing all users
    permission_classes = [IsAuthenticated] # this for allowing any user to acess this view
    def get(self, request):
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
        user_status = request.query_params.get('status', 'Active')

        if is_super_admin(request.user):
            users = User.objects.filter(
                status__iexact=user_status
            )
        elif is_admin(request.user):
            users = User.objects.filter(
                status__iexact=user_status
            )
            users = exclude_super_admin_created(users)
        else:
            users = User.objects.filter(
                Q(status__iexact=user_status)
            ).filter(
                Q(id=request.user.id) |
                Q(created_by=request.user)
            ).distinct()
        search = request.query_params.get("search", "").strip()
        if search:
            for word in search.split():
                users = users.filter(
                    Q(username__icontains=word) |
                    Q(email__icontains=word) |
                    Q(first_name__icontains=word) |
                    Q(last_name__icontains=word) |
                    Q(phone__icontains=word) |
                    Q(profile__name__icontains=word)
                )
        # Individual filters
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
            users = users.filter(phone__icontains=phone)

        # Profile is_default filter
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

        # Pagination
        paginator = PageNumberPagination()
        paginated_users = paginator.paginate_queryset(users, request)

        serializer = UserSerializer(
            paginated_users,
            many=True
        )
        return paginator.get_paginated_response(serializer.data)
    
    def post(self, request): # only admin and superadmin can create user
        if request.user.profile is None or request.user.profile.name.strip().casefold() not in ["admin", "super admin"]:
            return Response(
                {"error": "Only Admin or Super Admin can create users."},
                status=status.HTTP_403_FORBIDDEN
            )
        serializer = UserSerializer(data=request.data,context={'request': request})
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
                UserSerializer(user,context={'request': request}).data,
                status=status.HTTP_201_CREATED
            )
        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )
class UserDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get_user(self, pk, request):
        users = User.objects.filter(pk=pk,status='Active')
        if is_super_admin(request.user):
            pass
        elif is_admin(request.user):
            users = exclude_super_admin_created(users)
        else:
            users = users.filter(id=request.user.id)
        return users.first()
   
    def check_admin_permission(self, request):
        if (
            request.user.profile is None
            or request.user.profile.name.strip().casefold()
            not in ['admin', 'super admin']
        ):
            return Response(
                {
                    "error": "Only Admin and Super Admin can get update or delete users."
                },
                status=status.HTTP_403_FORBIDDEN
            )

        return None

    def get(self, request, pk):
        user = self.get_user(pk, request)
        if user is None:
            return Response(
                {"error": "User not found"},
                status=status.HTTP_404_NOT_FOUND
            )
        serializer = UserSerializer(user)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def put(self, request, pk):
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
        user = self.get_user(pk, request)
        if user is None:
            return Response(
                {"error": "User not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        is_admin = is_admin_or_super_admin(request.user)
        # if not request.data:
        if request.data.get('action') == 'delete':
            if not is_admin:
                return Response(
                    {"error": "You are not allowed to delete your account."},
                    status=status.HTTP_403_FORBIDDEN
                )
            user.status = 'Inactive'
            user.modified_by = request.user
            user.save(update_fields=[
                'status',
                'modified_by',
                'modified_at'
            ])
            message = (
                "Client deleted successfully"
                if user.profile and user.profile.name == "Client"
                else "User deleted successfully"
            )
            return Response(
                {"message": message},
                status=status.HTTP_200_OK
            )

        restricted_fields = ['profile', 'email', 'username', 'status']

        if not is_admin and any(
            field in request.data for field in restricted_fields
        ):
            return Response(
                {"error": "You cannot update profile, email, username or status."},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = UserSerializer(user,data=request.data,partial=True,
        context={'request': request})
    

        # serializer = UserSerializer(
        #     user,
        #     data=request.data,
        #     partial=True
        # )

        if serializer.is_valid():
            serializer.save(modified_by=request.user)
            return Response(serializer.data, status=status.HTTP_200_OK)

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST
        )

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
        authenticated_user = authenticate(
        request,
        username=user.username,
        password=password,)

        if authenticated_user is None:
            return Response(
                {"error": "Invalid password"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        user = authenticated_user
    

        

        # user = authenticate(
        #     request,
        #     username=user.username,
        #     password=password,
        # )

        # if user is None:
        #     return Response(
        #         {"error": "Invalid email or password"},
        #         status=status.HTTP_401_UNAUTHORIZED,
        #     )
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


class ClientListCreateAPI(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request): # to get the list of clients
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
    # def get_client(self, pk):
    #     try:
    #         return Client.objects.get(pk=pk, status='Active')
    #     except Client.DoesNotExist:
    #         return None

    def get(self, request, pk):
        client = self.get_client(pk,request) # calling helper method to get active client
        if client is None: # check krta h helper method ko clent mila ya nhi
            return Response(
                {"error": "Client not found"},
                status=status.HTTP_404_NOT_FOUND
            )

        serializer = ClientSerializer(client)
        return Response(serializer.data, status=status.HTTP_200_OK)

    
    def put(self, request, pk):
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
        client = self.get_client(pk,request)
        if client is None:
            return Response(
                {"error": "Client not found"},
                status=status.HTTP_404_NOT_FOUND
            )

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
    # def delete(self, request, pk):
    #     client = self.get_client(pk)

    #     if client is None:
    #         return Response(
    #             {"error": "Client not found"},
    #             status=status.HTTP_404_NOT_FOUND
    #         )

    #     client.status = 'Inactive'
    #     client.modified_by = request.user
    #     client.save(
    #         update_fields=['status', 'modified_by', 'modified_at']
    #     )

    #     return Response(
    #         {"message": "Client deactivated successfully"},
    #         status=status.HTTP_200_OK
    #     )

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
                project_status__name__iexact=project_status_filter
    )
        # project_status_filter = request.query_params.get('status', '').strip()
        # projects = self.get_queryset()
        # if project_status_filter:
        #     projects = projects.filter(
        #         project_status__name__iexact=project_status_filter
        #     )
        # project_status_filter = request.query_params.get('status', 'Active')
        # projects = self.get_queryset().filter(
        #     project_status__name__iexact=project_status_filter

        # project_status_filter = request.query_params.get('status', 'Active')
        # if project_status_filter.lower() == 'inactive':
        #     projects = Project.objects.filter(
        #         is_deleted=True
        #     ).prefetch_related('attachments').order_by('-id')
        # else:
        #     projects = self.get_queryset()

        # projects = get_accessible_projects(
        #     request.user,
        #     projects
        # )

        # profile_name = (
        #     request.user.profile.name.strip().casefold()
        #     if request.user.profile else ""
        # )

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
        # Only Admin and Super Admin can create projects
        allowed_profiles = ['Admin', 'Super Admin']
        user_profile = request.user.profile.name
        if user_profile not in allowed_profiles:
            return Response(
                {'error': 'You do not have permission to do this.'},
                status=status.HTTP_403_FORBIDDEN
            )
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
        project = self.get_project(pk,request)
        if project is None:
            return Response(
                {'error': 'Project not found.'},
                status=status.HTTP_404_NOT_FOUND
            )
         # Check project update permission
        if not can_update_project(request.user, project):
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
        project = self.get_project(pk, request)
        if project is None:
            return Response(
                {'error': 'Project not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Project soft delete
        # if not request.data:
        if request.data.get('action') == 'delete':
            if not is_admin_or_super_admin(request.user):
                return Response(
                    {'error': 'You do not have permission to delete this project.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            project.is_deleted = True
            project.deleted_at = timezone.now()
            project.modified_by = request.user
            project.save(
                update_fields=['is_deleted','modified_by','modified_at']     
            )
            return Response(
                {'message': 'Project deleted successfully.'},
                status=status.HTTP_200_OK
            )

        # Normal partial update permission
        if not can_update_project(request.user, project):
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
    def delete(self, request, pk, attachment_id=None):
    # Individual attachment hard delete
        if attachment_id is not None:
            if not is_admin_or_super_admin(request.user):
                return Response(
                    {'error': 'You do not have permission to delete this attachment.'},
                    status=status.HTTP_403_FORBIDDEN
                )
            project = self.get_project(pk, request)
            if project is None:
                return Response(
                    {'error': 'Project not found.'},
                    status=status.HTTP_404_NOT_FOUND
                )

            try:
                attachment = project.attachments.get(id=attachment_id)
            except ProjectAttachment.DoesNotExist:
                return Response(
                    {'error': 'Attachment not found in this project.'},
                    status=status.HTTP_404_NOT_FOUND
                )
            attachment.delete()
            return Response(
                {'message': 'Attachment deleted successfully.'},
                status=status.HTTP_200_OK
            )
        # Project soft delete
        project = self.get_project(pk)
        if project is None:
            return Response(
                {'error': 'Project not found.'},
                status=status.HTTP_404_NOT_FOUND
            )
        project.is_deleted = True
        project.deleted_at = timezone.now()
        project.modified_by = request.user
        project.save(
            update_fields=['is_deleted','deleted_at','modified_by','modified_at'])
    
        return Response(
            {'message': 'Project deleted successfully.'},
            status=status.HTTP_200_OK

        )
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
        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().list(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)
        if profile_name not in ['admin', 'superadmin']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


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

    # Common permission check
    def check_profile_permission(self, request, profile, action):

        logged_in_profile = self.get_profile_name(request.user)

        # Only Admin and Super Admin
        if logged_in_profile not in ['admin', 'superadmin']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Default profiles cannot be updated or deleted
        if profile.is_default:

            message = (
                "This is default profile. It cannot be updated."
                if action == "update"
                else "This is default profile. It cannot be deleted."
            )

            return Response(
                {"message": message},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Check profile creator
        creator_profile = (
            self.get_profile_name(profile.created_by)
            if profile.created_by else ""
        )

        # Admin cannot update/delete Super Admin-created profiles
        if (
            logged_in_profile == "admin"
            and creator_profile == "superadmin"
        ):
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return None

    # GET single profile
    def retrieve(self, request, *args, **kwargs):

        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().retrieve(request, *args, **kwargs)

    # PUT and PATCH
    def update(self, request, *args, **kwargs):

        profile = self.get_object()

        response = self.check_profile_permission(
            request, profile, "update"
        )

        if response:
            return response

        return super().update(request, *args, **kwargs)

    # DELETE
    def destroy(self, request, *args, **kwargs):

        profile = self.get_object()

        response = self.check_profile_permission(
            request, profile, "delete"
        )

        if response:
            return response

        # Hard delete
        profile.delete()

        return Response(
            {"message": "Profile deleted successfully."},
            status=status.HTTP_200_OK
        )

    

            


  

# class ProfileDetailView(generics.RetrieveUpdateDestroyAPIView):
#     queryset = Profile.objects.all()
#     serializer_class = ProfileSerializer
#     permission_classes = [IsAuthenticated]
#     def update(self, request, *args, **kwargs):
#         profile = self.get_object()
#         if profile.is_default:
#             return Response(
#                 {"message": "This is default profile. It cannot be updated."},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#         return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        profile = self.get_object()
        if profile.is_default:
            return Response(
                {"message": "This is default profile. It cannot be updated."},
                status=status.HTTP_400_BAD_REQUEST
            )
        return super().partial_update(request, *args, **kwargs)

    def delete(self, request, *args, **kwargs):
        profile = self.get_object()
        if profile.is_default:
            return Response(
                {"message": "This is default profile. it cannot be updated."},
                status=status.HTTP_400_BAD_REQUEST
            )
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

        # Super Admin can GET all records
        if profile_name == 'superadmin':
            return queryset

        # Admin cannot GET Super Admin-created records
        if profile_name == 'admin':
            return queryset.exclude(
                created_by__profile__name__iexact='Super Admin'
            )

        # Manager can GET only own created records
        if profile_name == 'manager':
            return queryset.filter(created_by=self.request.user)

        return ProjectType.objects.none()

    def list(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().list(request, *args, **kwargs)

    # POST
    def create(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)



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

        # Default ProjectType cannot be updated or deleted
        if project_type.is_default:
            message = (
                "This is default project type. It cannot be updated."
                if action == "update"
                else "This is default project type. It cannot be deleted."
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
        project_type = self.get_object()

        response = self.check_project_type_permission(
            request, project_type, "retrieve"
        )

        if response:
            return response

        return super().retrieve(request, *args, **kwargs)

    # PUT
    def update(self, request, *args, **kwargs):
        project_type = self.get_object()

        response = self.check_project_type_permission(
            request, project_type, "update"
        )

        if response:
            return response

        return super().update(request, *args, **kwargs)

    # PATCH
    def partial_update(self, request, *args, **kwargs):
        project_type = self.get_object()

        response = self.check_project_type_permission(
            request, project_type, "update"
        )

        if response:
            return response

        return super().partial_update(request, *args, **kwargs)

    # DELETE
    def destroy(self, request, *args, **kwargs):
        project_type = self.get_object()

        response = self.check_project_type_permission(
            request, project_type, "delete"
        )

        if response:
            return response

        project_type.delete()

        return Response(
            {"message": "Project type deleted successfully."},
            status=status.HTTP_200_OK
        )

    def perform_update(self, serializer):
        serializer.save(modified_by=self.request.user)


# class ProjectTypeListCreateView(generics.ListCreateAPIView):
#     queryset = ProjectType.objects.all().order_by('id')
#     serializer_class = ProjectTypeSerializer
#     permission_classes = [IsAuthenticated]
#     def get_profile_name(self, user):
#         profile = getattr(user, 'profile', None)
#         return (
#             profile.name.strip().casefold().replace(" ", "")
#             if profile else ""
#         )

#     # GET: Only Admin and Super Admin can view
#     def list(self, request, *args, **kwargs):
#         profile_name = self.get_profile_name(request.user)

#         if profile_name not in ['admin', 'superadmin']:
#             return Response(
#                 {"message": "You do not have permission for this."},
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         return super().list(request, *args, **kwargs)

#     # POST: Admin, Super Admin and Manager
#     def create(self, request, *args, **kwargs):
#         profile_name = self.get_profile_name(request.user)

#         if profile_name not in ['admin', 'superadmin', 'manager']:
#             return Response(
#                 {"message": "You do not have permission for this."},
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         return super().create(request, *args, **kwargs)

#     # Automatically save creator
#     def perform_create(self, serializer):
#         serializer.save(created_by=self.request.user)


# class ProjectTypeDetailView(generics.RetrieveUpdateDestroyAPIView):
#     queryset = ProjectType.objects.all()
#     serializer_class = ProjectTypeSerializer
#     permission_classes = [IsAuthenticated]

#     def get_profile_name(self, user):
#         profile = getattr(user, 'profile', None)

#         return (
#             profile.name.strip().casefold().replace(" ", "")
#             if profile else ""
#         )

#     # Common permission check
#     def check_project_type_permission(self, request, project_type, action):

#         logged_in_profile = self.get_profile_name(request.user)

#         # Only Admin and Super Admin can retrieve
#         if action == "retrieve":
#             if logged_in_profile not in ['admin', 'superadmin']:
#                 return Response(
#                     {"message": "You do not have permission for this."},
#                     status=status.HTTP_403_FORBIDDEN
#                 )
#             return None

#         # Only Admin, Super Admin and Manager
#         if logged_in_profile not in ['admin', 'superadmin', 'manager']:
#             return Response(
#                 {"message": "You do not have permission for this."},
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         # Default ProjectType cannot be updated or deleted
#         if project_type.is_default:
#             message = (
#                 "This is default project type. It cannot be updated."
#                 if action == "update"
#                 else "This is default project type. It cannot be deleted."
#             )

#             return Response(
#                 {"message": message},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#         creator_profile = (
#             self.get_profile_name(project_type.created_by)
#             if project_type.created_by else ""
#         )

#         # Super Admin can update/delete all non-default records
#         if logged_in_profile == "superadmin":
#             return None

#         # Admin cannot update/delete Super Admin-created records
#         if logged_in_profile == "admin":
#             if creator_profile == "superadmin":
#                 return Response(
#                     {"message": "You do not have permission for this."},
#                     status=status.HTTP_403_FORBIDDEN
#                 )
#             return None

#         # Manager can update/delete only own records
#         if logged_in_profile == "manager":
#             if project_type.created_by_id == request.user.id:
#                 return None

#         return Response(
#             {"message": "You do not have permission for this."},
#             status=status.HTTP_403_FORBIDDEN
#         )

#     # GET single ProjectType
#     def retrieve(self, request, *args, **kwargs):
#         project_type = self.get_object()

#         response = self.check_project_type_permission(
#             request, project_type, "retrieve"
#         )

#         if response:
#             return response

#         return super().retrieve(request, *args, **kwargs)

#     # PUT and PATCH
#     def update(self, request, *args, **kwargs):
#         project_type = self.get_object()

#         response = self.check_project_type_permission(
#             request, project_type, "update"
#         )

#         if response:
#             return response

#         return super().update(request, *args, **kwargs)

#     def partial_update(self, request, *args, **kwargs):
#         project_type = self.get_object()

#         response = self.check_project_type_permission(
#             request, project_type, "update"
#         )

#         if response:
#             return response

#         return super().partial_update(request, *args, **kwargs)

#     # DELETE
#     def destroy(self, request, *args, **kwargs):
#         project_type = self.get_object()

#         response = self.check_project_type_permission(
#             request, project_type, "delete"
#         )

#         if response:
#             return response

#         project_type.delete()

#         return Response(
#             {"message": "Project type deleted successfully."},
#             status=status.HTTP_200_OK
#         )

#     # Save modified_by during update
#     def perform_update(self, serializer):
#         serializer.save(modified_by=self.request.user)


class ProjectStatusListCreateView(generics.ListCreateAPIView):
    queryset = ProjectStatus.objects.all().order_by('id')
    serializer_class = ProjectStatusSerializer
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

        queryset = ProjectStatus.objects.all().order_by('id')

        # Super Admin can GET all records
        if profile_name == 'superadmin':
            return queryset

        # Admin cannot GET Super Admin-created records
        if profile_name == 'admin':
            return queryset.exclude(
                created_by__profile__name__iexact='Super Admin'
            )

        # Manager can GET only own created records
        if profile_name == 'manager':
            return queryset.filter(created_by=self.request.user)

        return ProjectStatus.objects.none()

    def list(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().list(request, *args, **kwargs)

    # POST
    def create(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class ProjectStatusDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = ProjectStatus.objects.all()
    serializer_class = ProjectStatusSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # Common permission check
    def check_project_status_permission(self, request, project_status, action):

        logged_in_profile = self.get_profile_name(request.user)

        creator_profile = (
            self.get_profile_name(project_status.created_by)
            if project_status.created_by else ""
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
                if project_status.created_by_id == request.user.id:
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
        if project_status.is_default:
            message = (
                "This is default project status. It cannot be updated."
                if action == "update"
                else "This is default project status. It cannot be deleted."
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

        # Manager can update/delete only own created records
        if logged_in_profile == "manager":
            if project_status.created_by_id == request.user.id:
                return None

        return Response(
            {"message": "You do not have permission for this."},
            status=status.HTTP_403_FORBIDDEN
        )

    # GET single
    def retrieve(self, request, *args, **kwargs):
        project_status = self.get_object()

        response = self.check_project_status_permission(
            request, project_status, "retrieve"
        )

        if response:
            return response

        return super().retrieve(request, *args, **kwargs)

    # PUT
    def update(self, request, *args, **kwargs):
        project_status = self.get_object()

        response = self.check_project_status_permission(
            request, project_status, "update"
        )

        if response:
            return response

        return super().update(request, *args, **kwargs)

    # PATCH
    def partial_update(self, request, *args, **kwargs):
        project_status = self.get_object()

        response = self.check_project_status_permission(
            request, project_status, "update"
        )

        if response:
            return response

        return super().partial_update(request, *args, **kwargs)

    # DELETE
    def destroy(self, request, *args, **kwargs):
        project_status = self.get_object()

        response = self.check_project_status_permission(
            request, project_status, "delete"
        )

        if response:
            return response

        project_status.delete()

        return Response(
            {"message": "Project status deleted successfully."},
            status=status.HTTP_200_OK
        )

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
        profile_name = self.get_profile_name(request.user)

        if profile_name not in [
            "admin", "superadmin", "manager", "teamleader"
        ]:
            return Response(
                {"error": "You do not have permission to view project mappings."},
                status=status.HTTP_403_FORBIDDEN
            )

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
        if profile_name == "admin":
            mappings = mappings.exclude(
                created_by__profile__name__iexact="Super Admin"
            )

        # Manager can see only self-created mappings
        elif profile_name == "manager":
            mappings = mappings.filter(
                created_by=request.user
            )

        # Team Leader can see self-created and assigned mappings
        elif profile_name == "teamleader":
            mappings = mappings.filter(
                Q(created_by=request.user) |
                Q(team_leaders=request.user)
            ).distinct()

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
        profile_name = self.get_profile_name(request.user)

        if profile_name not in [
            "manager", "admin", "superadmin", "teamleader"
        ]:
            return Response(
                {"error": "You do not have permission to create project mapping."},
                status=status.HTTP_403_FORBIDDEN
            )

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
        profile_name = self.get_profile_name(request.user)

        if profile_name not in [
            "superadmin", "admin", "manager", "teamleader"
        ]:
            return Response(
                {"error": "You do not have permission to update project mapping."},
                status=status.HTTP_403_FORBIDDEN
            )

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

    # PATCH: Partial Update / Delete
    def patch(self, request, pk):
        profile_name = self.get_profile_name(request.user)

        if profile_name not in [
            "superadmin", "admin", "manager", "teamleader"
        ]:
            return Response(
                {"error": "You do not have permission to update or delete project mapping."},
                status=status.HTTP_403_FORBIDDEN
            )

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

        else:
            # Empty body means delete mapping
            if not request.data:
                mapping.delete()

                return Response(
                    {"message": "Project mapping deleted successfully."},
                    status=status.HTTP_200_OK
                )

        serializer = ProjectMappingSerializer(
            mapping,
            data=request.data,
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


# class ProjectMappingListCreateAPI(APIView):
#     permission_classes = [IsAuthenticated]
#     # Common profile helper
#     def get_profile_name(self, user):
#         return (
#             user.profile.name.strip().casefold()
#             if user.profile else ""
#         )
    
#     def get(self, request):
#         profile_name = self.get_profile_name(request.user)

#         if profile_name not in ["admin", "super admin", "manager", "teamleader"]:
#             return Response(
#                 {"error": "You do not have permission to view project mappings."},
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         mappings = (
#             ProjectMapping.objects
#             .select_related(
#                 "project",
#                 "project__project_type",
#                 "project__project_status",
#                 "project__manager"
#             )
#             .prefetch_related(
#                 "team_leaders",
#                 "team_leaders__profile",
#                 "developers",
#                 "developers__profile"
#             )
#             .filter(project__is_deleted=False)
#             .order_by("-id")
#         )

#         # Admin cannot see Super Admin-created mappings
#         if profile_name == "admin":
#             mappings = mappings.exclude(
#                 created_by__profile__name__iexact="Super Admin"
#             )

#         # Manager can see only mappings created by themselves
#         elif profile_name == "manager":
#             mappings = mappings.filter(created_by=request.user)

#         # Team Leader can see only mappings created by themselves
#         elif profile_name == "teamleader":
#             mappings = mappings.filter(created_by=request.user)


#         paginator = PageNumberPagination()
#         paginated_mappings = paginator.paginate_queryset(mappings, request)

#         serializer = ProjectMappingSerializer(
#             paginated_mappings,
#             many=True,
#             context={"request": request}
#         )

#         return paginator.get_paginated_response(serializer.data)

        
#     def post(self, request):
#         profile_name = self.get_profile_name(request.user)
#         # Permission check
#         if profile_name not in ["manager", "admin", "super admin", "teamleader"]:
#             return Response(
#                 {
#                     "error": "You do not have permission to create project mapping."
#                 },
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         # TeamLeader can send only project and developers
#         if profile_name == "teamleader":
#             if set(request.data.keys()) != {"project", "developers"}:
#                 return Response(
#                     {
#                         "error": "You do not have permission ."
#                     },
#                     status=status.HTTP_400_BAD_REQUEST
#                 )

#         serializer = ProjectMappingSerializer(
#             data=request.data,
#             context={"request": request}
#         )

#         if serializer.is_valid():

#             # Create a NEW mapping for every allowed role
#             mapping = serializer.save(
#                 created_by=request.user,
#                 modified_by=request.user
#             )

#             response_serializer = ProjectMappingSerializer(
#                 mapping,
#                 context={"request": request}
#             )

#             return Response(
#                 {
#                     "message": "Project mapping created successfully.",
#                     "data": response_serializer.data
#                 },
#                 status=status.HTTP_201_CREATED
#             )

#         return Response(
#             serializer.errors,
#             status=status.HTTP_400_BAD_REQUEST
#         )

# class ProjectMappingDetailAPI(APIView):
#     permission_classes = [IsAuthenticated]
#     # Common profile helper
#     def get_profile_name(self, user):
#         return (
#             user.profile.name.strip().casefold()
#             if user.profile else ""
#         )

#     def get_object(self, request, pk):
#         profile_name = self.get_profile_name(request.user)

#         if profile_name not in ["admin", "super admin", "manager", "teamleader"]:
#             return None

#         mappings = (
#             ProjectMapping.objects
#             .select_related(
#                 "project",
#                 "project__project_type",
#                 "project__project_status",
#                 "project__manager"
#             )
#             .prefetch_related(
#                 "team_leaders",
#                 "team_leaders__profile",
#                 "developers",
#                 "developers__profile"
#             )
#             .filter(
#                 id=pk,
#                 project__is_deleted=False
#             )
#         )

#         if profile_name == "admin":
#             mappings = mappings.exclude(
#                 created_by__profile__name__iexact="Super Admin"
#             )

#         elif profile_name in ["manager", "teamleader"]:
#             mappings = mappings.filter(created_by=request.user)

#         return mappings.first()

#     def get(self, request, pk):

#         mapping = self.get_object(request, pk)

#         if mapping is None:
#             return Response(
#                 {
#                     "error": "You do not have permission to view this mapping."
#                 },
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         serializer = ProjectMappingSerializer(
#             mapping,
#             context={"request": request}
#         )

#         return Response(
#             serializer.data,
#             status=status.HTTP_200_OK
#         )

#     # PUT: Complete update
#     def put(self, request, pk):
#         profile_name = (
#             self.get_profile_name(request.user)
#             .strip()
#             .casefold()
#             .replace(" ", "")
#         )

#         if profile_name not in ["superadmin", "admin", "manager", "teamleader"]:
#             return Response(
#                 {
#                     "error": "You do not have permission to update project mapping."
#                 },
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         # Get mapping according to profile permissions
#         mappings = ProjectMapping.objects.filter(
#             id=pk,
#             project__is_deleted=False
#         )

#         if profile_name == "superadmin":
#             pass

#         elif profile_name == "admin":
#             mappings = mappings.exclude(
#                 created_by__profile__name__iexact="Super Admin"
#             )

#         elif profile_name in ["manager", "teamleader"]:
#             mappings = mappings.filter(
#                 created_by=request.user
#             )

#         mapping = mappings.first()

#         if mapping is None:
#             return Response(
#                 {
#                     "error": "Mapping not found or you do not have permission."
#                 },
#                 status=status.HTTP_404_NOT_FOUND
#             )

#         # TeamLeader can update only developers
#         if profile_name == "teamleader":
#             if not request.data or set(request.data.keys()) != {"developers"}:
#                 return Response(
#                     {
#                         "error": "TeamLeader can update only the developers field."
#                     },
#                     status=status.HTTP_400_BAD_REQUEST
#                 )

#             serializer = ProjectMappingSerializer(
#                 mapping,
#                 data=request.data,
#                 partial=True,
#                 context={"request": request}
#             )

#         else:
#             # Super Admin, Admin and Manager: Complete update
#             serializer = ProjectMappingSerializer(
#                 mapping,
#                 data=request.data,
#                 context={"request": request}
#             )

#         if serializer.is_valid():
#             updated_mapping = serializer.save(
#                 modified_by=request.user
#             )

#             response_serializer = ProjectMappingSerializer(
#                 updated_mapping,
#                 context={"request": request}
#             )

#             return Response(
#                 {
#                     "message": "Project mapping updated successfully.",
#                     "data": response_serializer.data
#                 },
#                 status=status.HTTP_200_OK
#             )

#         return Response(
#             serializer.errors,
#             status=status.HTTP_400_BAD_REQUEST
#         )

#         # PATCH: Partial update
#     def patch(self, request, pk):
#         profile_name = (
#             self.get_profile_name(request.user)
#             .strip()
#             .casefold()
#             .replace(" ", "")
#         )

#         if profile_name not in ["superadmin", "admin", "manager", "teamleader"]:
#             return Response(
#                 {
#                     "error": "You do not have permission to update or delete project mapping."
#                 },
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         # Get mapping according to profile permissions
#         mappings = ProjectMapping.objects.filter(
#             id=pk,
#             project__is_deleted=False
#         )

#         if profile_name == "superadmin":
#             pass

#         elif profile_name == "admin":
#             mappings = mappings.exclude(
#                 created_by__profile__name__iexact="Super Admin"
#             )

#         elif profile_name in ["manager", "teamleader"]:
#             mappings = mappings.filter(
#                 created_by=request.user
#             )

#         mapping = mappings.first()

#         if mapping is None:
#             return Response(
#                 {
#                     "error": "Mapping not found or you do not have permission."
#                 },
#                 status=status.HTTP_404_NOT_FOUND
#             )

#         # TeamLeader can update only developers
#         if profile_name == "teamleader":

#             if not request.data or set(request.data.keys()) != {"developers"}:
#                 return Response(
#                     {
#                         "error": "TeamLeader can update only the developers field."
#                     },
#                     status=status.HTTP_400_BAD_REQUEST
#                 )

#         else:
#             # Empty body means delete mapping
#             if not request.data:
#                 mapping.delete()

#                 return Response(
#                     {
#                         "message": "Project mapping deleted successfully."
#                     },
#                     status=status.HTTP_200_OK
#                 )

#         # Partial update
#         serializer = ProjectMappingSerializer(
#             mapping,
#             data=request.data,
#             partial=True,
#             context={"request": request}
#         )

#         if serializer.is_valid():
#             updated_mapping = serializer.save(
#                 modified_by=request.user
#             )

#             response_serializer = ProjectMappingSerializer(
#                 updated_mapping,
#                 context={"request": request}
#             )

#             return Response(
#                 {
#                     "message": "Project mapping updated successfully.",
#                     "data": response_serializer.data
#                 },
#                 status=status.HTTP_200_OK
#             )

#         return Response(
#             serializer.errors,
#             status=status.HTTP_400_BAD_REQUEST
#         )


class TaskStatusListCreateView(generics.ListCreateAPIView):
    queryset = TaskStatus.objects.all().order_by('id')
    serializer_class = TaskStatusSerializer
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

        queryset = TaskStatus.objects.all().order_by('id')

        # Super Admin can GET all records
        if profile_name == 'superadmin':
            return queryset

        # Admin cannot GET Super Admin-created records
        if profile_name == 'admin':
            return queryset.exclude(
                created_by__profile__name__iexact='Super Admin'
            )

        # Manager can GET only own created records
        if profile_name == 'manager':
            return queryset.filter(created_by=self.request.user)

        return TaskStatus.objects.none()

    def list(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().list(request, *args, **kwargs)

    # POST
    def create(self, request, *args, **kwargs):
        profile_name = self.get_profile_name(request.user)

        if profile_name not in ['admin', 'superadmin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class TaskStatusDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = TaskStatus.objects.all()
    serializer_class = TaskStatusSerializer
    permission_classes = [IsAuthenticated]

    def get_profile_name(self, user):
        profile = getattr(user, 'profile', None)

        return (
            profile.name.strip().casefold().replace(" ", "")
            if profile else ""
        )

    # Common permission check
    def check_task_status_permission(self, request, task_status, action):

        logged_in_profile = self.get_profile_name(request.user)

        creator_profile = (
            self.get_profile_name(task_status.created_by)
            if task_status.created_by else ""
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
                if task_status.created_by_id == request.user.id:
                    return None

            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Only Super Admin, Admin and Manager
        # can update/delete
        if logged_in_profile not in ['superadmin', 'admin', 'manager']:
            return Response(
                {"message": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Default records cannot be updated or deleted
        if task_status.is_default:
            message = (
                "This is default task status. It cannot be updated."
                if action == "update"
                else "This is default task status. It cannot be deleted."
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

        # Manager can update/delete only own records
        if logged_in_profile == "manager":
            if task_status.created_by_id == request.user.id:
                return None

        return Response(
            {"message": "You do not have permission for this."},
            status=status.HTTP_403_FORBIDDEN
        )

    # GET single
    def retrieve(self, request, *args, **kwargs):
        task_status = self.get_object()

        response = self.check_task_status_permission(
            request, task_status, "retrieve"
        )

        if response:
            return response

        return super().retrieve(request, *args, **kwargs)

    # PUT
    def update(self, request, *args, **kwargs):
        task_status = self.get_object()

        response = self.check_task_status_permission(
            request, task_status, "update"
        )

        if response:
            return response

        return super().update(request, *args, **kwargs)

    # PATCH
    def partial_update(self, request, *args, **kwargs):
        task_status = self.get_object()

        response = self.check_task_status_permission(
            request, task_status, "update"
        )

        if response:
            return response

        return super().partial_update(request, *args, **kwargs)

    # DELETE
    def destroy(self, request, *args, **kwargs):
        task_status = self.get_object()

        response = self.check_task_status_permission(
            request, task_status, "delete"
        )

        if response:
            return response

        task_status.delete()

        return Response(
            {"message": "Task status deleted successfully."},
            status=status.HTTP_200_OK
        )

    # Save modified_by during update
    def perform_update(self, serializer):
        serializer.save(modified_by=self.request.user)


# class TaskStatusListCreateView(generics.ListCreateAPIView):
#     queryset = TaskStatus.objects.all().order_by('id')
#     serializer_class = TaskStatusSerializer
#     permission_classes = [IsAuthenticated]

#     def get_profile_name(self, user):
#         profile = getattr(user, 'profile', None)

#         return (
#             profile.name.strip().casefold().replace(" ", "")
#             if profile else ""
#         )

#     # GET: Only Admin and Super Admin
#     def list(self, request, *args, **kwargs):
#         profile_name = self.get_profile_name(request.user)

#         if profile_name not in ['admin', 'superadmin']:
#             return Response(
#                 {"message": "You do not have permission for this."},
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         return super().list(request, *args, **kwargs)

#     # POST: Admin, Super Admin and Manager
#     def create(self, request, *args, **kwargs):
#         profile_name = self.get_profile_name(request.user)

#         if profile_name not in ['admin', 'superadmin', 'manager']:
#             return Response(
#                 {"message": "You do not have permission for this."},
#                 status=status.HTTP_403_FORBIDDEN
#             )

#         return super().create(request, *args, **kwargs)
#     # Save created_by automatically
#     def perform_create(self, serializer):
#         serializer.save(created_by=self.request.user)

# class TaskStatusDetailView(generics.RetrieveUpdateDestroyAPIView):
#     queryset = TaskStatus.objects.all()
#     serializer_class = TaskStatusSerializer
#     permission_classes = [IsAuthenticated]
#     def get_profile_name(self, user):
#         profile = getattr(user, 'profile', None)

#         return (
#             profile.name.strip().casefold().replace(" ", "")
#             if profile else ""
#         )
#     # Common permission check
#     def check_task_status_permission(self, request, task_status, action):
#         logged_in_profile = self.get_profile_name(request.user)
#         # GET: Only Admin and Super Admin
#         if action == "retrieve":
#             if logged_in_profile not in ['admin', 'superadmin']:
#                 return Response(
#                     {"message": "You do not have permission for this."},
#                     status=status.HTTP_403_FORBIDDEN
#                 )
#             return None
#         # Only Admin, Super Admin and Manager
#         if logged_in_profile not in ['admin', 'superadmin', 'manager']:
#             return Response(
#                 {"message": "You do not have permission for this."},
#                 status=status.HTTP_403_FORBIDDEN
#             )
#         # Default TaskStatus cannot be updated or deleted
#         if task_status.is_default:
#             message = (
#                 "This is default task status. It cannot be updated."
#                 if action == "update"
#                 else "This is default task status. It cannot be deleted."
#             )

#             return Response(
#                 {"message": message},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#         creator_profile = (
#             self.get_profile_name(task_status.created_by)
#             if task_status.created_by else ""
#         )

#         # Super Admin can update/delete all non-default records
#         if logged_in_profile == "superadmin":
#             return None

#         # Admin cannot update/delete Super Admin-created records
#         if logged_in_profile == "admin":
#             if creator_profile == "superadmin":
#                 return Response(
#                     {"message": "You do not have permission for this."},
#                     status=status.HTTP_403_FORBIDDEN
#                 )
#             return None

#         # Manager can update/delete only own records
#         if logged_in_profile == "manager":
#             if task_status.created_by_id == request.user.id:
#                 return None

#         return Response(
#             {"message": "You do not have permission for this."},
#             status=status.HTTP_403_FORBIDDEN
#         )

#     # GET single TaskStatus
#     def retrieve(self, request, *args, **kwargs):
#         task_status = self.get_object()

#         response = self.check_task_status_permission(
#             request, task_status, "retrieve"
#         )

#         if response:
#             return response

#         return super().retrieve(request, *args, **kwargs)

#     # PUT
#     def update(self, request, *args, **kwargs):
#         task_status = self.get_object()

#         response = self.check_task_status_permission(
#             request, task_status, "update"
#         )

#         if response:
#             return response

#         return super().update(request, *args, **kwargs)

#     # PATCH
#     def partial_update(self, request, *args, **kwargs):
#         task_status = self.get_object()

#         response = self.check_task_status_permission(
#             request, task_status, "update"
#         )

#         if response:
#             return response

#         return super().partial_update(request, *args, **kwargs)

#     # DELETE
#     def destroy(self, request, *args, **kwargs):
#         task_status = self.get_object()

#         response = self.check_task_status_permission(
#             request, task_status, "delete"
#         )

#         if response:
#             return response

#         task_status.delete()

#         return Response(
#             {"message": "Task status deleted successfully."},
#             status=status.HTTP_200_OK
#         )
#     # Save modified_by during update
#     def perform_update(self, serializer):
#         serializer.save(modified_by=self.request.user)
# class TaskStatusListCreateView(generics.ListCreateAPIView):
#     queryset = TaskStatus.objects.all().order_by('id')
#     serializer_class = TaskStatusSerializer
#     permission_classes = [AllowAny]

# class TaskStatusDetailView(generics.RetrieveUpdateDestroyAPIView):
#     queryset = TaskStatus.objects.all()
#     serializer_class = TaskStatusSerializer
#     permission_classes = [AllowAny]
#     def update(self, request, *args, **kwargs):
#         task_status = self.get_object()
#         if task_status.is_default:
#             return Response(
#                 {"message": "This is default task status. It cannot be updated."},
#                 status=status.HTTP_400_BAD_REQUEST
#             )
#         return super().update(request, *args, **kwargs)

#     def partial_update(self, request, *args, **kwargs):
#         task_status = self.get_object()
#         if task_status.is_default:
#             return Response(
#                 {"message": "This is default task status. It cannot be updated."},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#         return super().partial_update(request, *args, **kwargs)

#     def delete(self, request, *args, **kwargs):
#         task_status = self.get_object()
#         if task_status.is_default:
#             return Response(
#                 {"message": "This is default task status. It cannot be deleted."},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#         task_status.delete()

#         return Response(
#             {"message": "Task status deleted successfully."},
#             status=status.HTTP_200_OK
#         )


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
        active_status = ProjectStatus.objects.filter(
            name__iexact='Active'
        ).first()

        if active_status:
            Project.objects.filter(
                id__in=restored_ids,
                project_status__name__iexact='Inactive'
            ).update(project_status=active_status)
        # deleted_projects.update(
        #     is_deleted=False,
        #     deleted_at=None
        # )

        # Change project_status from Inactive to Active
        # Project.objects.filter(
        #     id__in=restored_ids,
        #     project_status__iexact='Inactive'
        # ).update(project_status='Active')

        # Find projects that are already active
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
            .filter(is_deleted=False)
            .select_related('project','project__project_type','project__project_status','status',
                'created_by__profile','modified_by__profile')
            .select_related('assign_to__profile')
            # .prefetch_related(
            #     'assign_to__profile'
            # )
            .order_by('-id')
        )

    def get(self, request):
        tasks = self.get_queryset()
        tasks = get_accessible_tasks(
            request.user,
            tasks
        )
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
        allowed_profiles = ['admin', 'superadmin', 'manager', 'teamleader']
        profile_name = (
            request.user.profile.name.strip().casefold().replace(" ", "")
            if request.user.profile else ""
        )
        # Check task creation permission
        if profile_name not in allowed_profiles:
            return Response(
                {'error': 'You do not have permission to create tasks.'},
                status=status.HTTP_403_FORBIDDEN
            )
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
                created_by=request.user
            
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

class ProjectPercentageAPI(APIView):
    permission_classes = [IsAuthenticated]
    def get(self, request, project_id):
        profile_name = (
    request.user.profile.name.strip().casefold()
    if request.user.profile else ""
)
        if profile_name not in ['super admin', 'admin', 'manager']:
            return Response({
                'error': 'You do not have permission to view project percentage.'
            }, status=status.HTTP_403_FORBIDDEN)

        accessible_projects = get_accessible_projects(
            request.user,
            Project.objects.filter(is_deleted=False)
        )

        project = get_object_or_404(
            accessible_projects,
            id=project_id
)
        # project = get_object_or_404(Project, id=project_id)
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

        return Response({'total_tasks': total_tasks,'completed_tasks': completed_tasks,
                    'completion_percentage': percentage
                    }, status=status.HTTP_200_OK)


class ProjectTaskDetailAPI(APIView):
    permission_classes = [IsAuthenticated]
    def has_task_modify_permission(self, user, task):
        profile_name = (
            user.profile.name.strip().casefold().replace(" ", "")
            if user.profile else ""
        )
        # Super Admin can update all tasks
        if profile_name == 'superadmin':
            return True

        # Admin cannot update Super Admin-created tasks
        if profile_name == 'admin':
            creator_profile = (
                task.created_by.profile.name.strip().casefold().replace(" ", "")
                if task.created_by and task.created_by.profile
                else ""
            )
            return creator_profile != 'superadmin'

        # Manager can update only self-created tasks
        if profile_name == 'manager':
            return task.created_by_id == user.id

        # Team Leader can update own mapped tasks
        # OR tasks assigned to him
        if profile_name == 'teamleader':
            is_mapped = ProjectMapping.objects.filter(
                project=task.project,
                team_leaders=user
            ).exists()

            if task.created_by_id == user.id and is_mapped:
                return True

            return task.assign_to_id == user.id

        # Developer can update only assigned tasks
        if profile_name == 'developer':
            return task.assign_to_id == user.id

        return False


    # def has_task_modify_permission(self, user, task):
    #     profile_name = (
    #         user.profile.name.strip().casefold().replace(" ", "")
    #         if user.profile else ""
    #     )
    #     # Admin and Super Admin can update all tasks
    #     if profile_name in ['admin', 'superadmin']:
    #         return True
    #     # Manager can update only their created tasks
    #     # in their managed project
    #     if profile_name == 'manager':
    #         return (
    #             task.created_by_id == user.id
    #             and task.project
    #             and task.project.manager_id == user.id
    #         )
    #     # Check whether Team Leader is mapped to this project
    #     is_mapped = ProjectMapping.objects.filter(
    #         project=task.project,
    #         team_leaders=user
    #     ).exists()

    #     # Team Leader who created the task can update all editable fields
    #     if profile_name == 'teamleader':
    #         if task.created_by_id == user.id and is_mapped:
    #             return True

    #         # Assigned Team Leader can update limited fields
    #         # return task.assign_to.filter(id=user.id).exists()
    #         return task.assign_to_id == user.id

    #     # Assigned Developer can update limited fields
    #     if profile_name == 'developer':
    #         return task.assign_to_id == user.id
    #         # return task.assign_to.filter(id=user.id).exists()

    #     return False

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

    # def get_task(self, pk, request):
    #     try:
    #         tasks = ProjectTask.objects.filter(
    #             is_deleted=False
    #         ).select_related('project','project__project_type','project__project_status','assign_by','assign_by__profile',
    #             'status','created_by__profile','modified_by__profile'
    #         ).prefetch_related('assign_to__profile')
    #         tasks = get_accessible_tasks( request.user,tasks)
    #         return tasks.get(pk=pk)
    #     except ProjectTask.DoesNotExist:
    #         return None
        
    # def has_task_modify_permission(self, user, task):
    #     profile_name = (
    #         user.profile.name.strip().casefold()
    #         if user.profile else ""
    #     )
    #     # Admin and Super Admin can modify any task
    #     if profile_name in ['admin', 'super admin']:
    #         return True
    #     # Manager and Team Leader can modify
    #     # only tasks created by themselves
    #     if profile_name in ['manager', 'team leader']:
    #         return task.created_by_id == user.id

    #     return False
    
    # def get_task(self, pk, request):
    #     try:
    #         tasks = ProjectTask.objects.filter(
    #             is_deleted=False
    #         ).select_related(
    #             'project',
    #             'assign_by',
    #             'assign_to',
    #             'assign_by__profile',
    #             'assign_to__profile'
    #         )
    #         tasks = get_accessible_tasks(
    #             request.user,
    #             tasks
    #         )
    #         return tasks.get(pk=pk)
    #     except ProjectTask.DoesNotExist:
    #         return None

    # GET - Retrieve single task
    def get(self, request, pk):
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
        task = self.get_task(pk,request)
        if task is None:
            return Response(
                {'error': 'Task not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

        if not self.has_task_modify_permission(request.user, task):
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
        task = self.get_task(pk,request)
        if task is None:
            return Response(
                {'error': 'Task not found.'},
                status=status.HTTP_404_NOT_FOUND
            )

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
        # PATCH without content - Soft Delete
        # if not request.data:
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
        # PATCH with content - Normal Partial Update
        if not self.has_task_modify_permission(request.user, task):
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


# def can_access_task_comments(user, task):
#     profile_name = (
#         user.profile.name.strip().casefold()
#         if user.profile else ""
#     )

#     # Super Admin and Admin can comment on all tasks
#     if profile_name in ['super admin', 'admin']:
#         return True

#     # Other users can comment only if they created
#     # the task or are assigned to the task
#     if task.created_by_id == user.id:
#         return True

#     if task.assign_to.id==user.id:
#         return True

#     return False

# def get_accessible_task_comments(user, queryset):
#     profile_name = (
#         user.profile.name.strip().casefold()
#         if user.profile else ""
#     )
#     # Super Admin can see all comments
#     if profile_name == 'super admin':
#         return queryset
#     # Admin cannot see comments created by Super Admin
#     if profile_name == 'admin':
#         return queryset.exclude(
#             user__profile__name__iexact='Super Admin'
#         )
#     # Other users can see comments on tasks
#     # created by them or assigned to them
#     return queryset.filter(
#         Q(task__created_by=user) |
#         Q(task__assign_to=user)
#     ).distinct()

# def can_access_task_comments(user, task):
#     profile_name = (
#         user.profile.name.strip().casefold()
#         if user.profile else ""
#     )
#     # Super Admin and Admin can comment on all tasks
#     if profile_name in ['super admin', 'admin']:
#         return True
#     # Other users can comment only on tasks assigned by them or assigned to them
#     if user.id in [task.assign_by_id, task.assign_to_id]:
#         return True
#     return False

# def get_accessible_task_comments(user, queryset):
#     profile_name = (
#         user.profile.name.strip().casefold()
#         if user.profile else ""
#     )
#     # Super Admin can see all comments
#     if profile_name == 'super admin':
#         return queryset
#     # Admin cannot see comments created by Super Admin
#     if profile_name == 'admin':
#         return queryset.exclude(
#             user__profile__name__iexact='Super Admin'
#         )
#     # Other users can see comments only on tasks assigned by them or assigned to them
#     return queryset.filter(
#         Q(task__assign_by=user) |
#         Q(task__assign_to=user)
#     ).distinct()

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
    # def get_queryset(self):
    #     return (
    #         TaskComment.objects
    #         .filter(task__is_deleted=False)
    #         .select_related('task', 'user')
    #         .order_by('-id')
    #     )

    def get(self, request):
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
    
    # def post(self, request):
    #     serializer = TaskCommentSerializer(
    #         data=request.data,
    #         context={'request': request}
    #     )
    #     if serializer.is_valid():
    #         task = serializer.validated_data.get('task')
    #         # Check whether user can comment on this task
    #         if not can_access_task_comments(request.user, task):
    #             return Response(
    #                 {'error': 'You do not have permission to comment on this task.'},
    #                 status=status.HTTP_403_FORBIDDEN
    #             )
    #         comment = serializer.save(user=request.user)
    #         response_serializer = TaskCommentSerializer(
    #             comment,
    #             context={'request': request}
    #         )
    #         return Response(
    #             response_serializer.data,
    #             status=status.HTTP_201_CREATED
    #         )
    #     return Response(
    #         serializer.errors,
    #         status=status.HTTP_400_BAD_REQUEST
    #     )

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
    # def get_object(self, pk, request):
    #     comments = TaskComment.objects.select_related('task','user','user__profile'
    #     ).filter(
    #         task__is_deleted=False
    #     )

    #     comments = get_accessible_task_comments(
    #         request.user,
    #         comments
    #     )

    #     return get_object_or_404(comments, pk=pk)
    # def get(self, request, pk):
    #     comment = self.get_object(pk,request)
    #     if not can_access_task_comments(request.user, comment.task):
    #         return Response(
    #             {'error': 'You do not have permission to view this comment.'},
    #             status=status.HTTP_403_FORBIDDEN
    #         )
    #     serializer = TaskCommentSerializer(
    #         comment,
    #         context={'request': request}
    #     )
    #     return Response(
    #         serializer.data,
    #         status=status.HTTP_200_OK
    #     )
    def put(self, request, pk):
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
            .filter(is_deleted=False)
            .select_related(
                'task',
                'task__project',
                'status',
                'assign_to__profile',
                'created_by__profile',
                'modified_by__profile'
            )
            .prefetch_related('comments')
            .order_by('-id')
        )

    # GET: SubTask list
    def get(self, request):
        profile_name = self.get_profile_name(request.user)
        allowed_profiles = [
            'superadmin',
            'admin',
            'manager',
            'teamleader',
            'developer'
        ]

        if profile_name not in allowed_profiles:
            return Response(
                {"error": "You do not have permission for this."},
                status=status.HTTP_403_FORBIDDEN
            )
        subtasks = get_accessible_subtasks(
            request.user,
            self.get_queryset()
        )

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

        allowed_profiles = [
            'superadmin',
            'admin',
            'manager',
            'teamleader'
        ]

        if profile_name not in allowed_profiles:
            return Response(
                {"error": "You do not have permission to create a SubTask."},
                status=status.HTTP_403_FORBIDDEN
            )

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
        subtask = self.get_subtask(pk, request)

        if not subtask:
            return Response(
                {"error": "SubTask not found or you do not have permission to view it."},
                status=status.HTTP_404_NOT_FOUND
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

    # Permission to update
    def has_modify_permission(self, user, subtask):
        profile_name = self.get_profile_name(user)

        if profile_name == 'superadmin':
            return True

        if profile_name == 'admin':
            return not (
                subtask.created_by
                and self.get_profile_name(subtask.created_by) == 'superadmin'
            )

        if profile_name in ['manager', 'teamleader']:
            return subtask.created_by_id == user.id

        if profile_name == 'developer':
            return subtask.assign_to_id == user.id

        return False

    # Permission to delete
    def has_delete_permission(self, user, subtask):
        profile_name = self.get_profile_name(user)

        if profile_name == 'superadmin':
            return True

        if profile_name == 'admin':
            return not (
                subtask.created_by
                and self.get_profile_name(subtask.created_by) == 'superadmin'
            )

        if profile_name in ['manager', 'teamleader']:
            return subtask.created_by_id == user.id

        return False

    # PUT: Full update
    def put(self, request, pk):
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

        if not self.has_modify_permission(request.user, subtask):
            return Response(
                {"error": "You do not have permission to update this SubTask."},
                status=status.HTTP_403_FORBIDDEN
            )

        if self.get_profile_name(request.user) == 'developer':
            return Response(
                {"error": "You do not have permission to update this SubTask."},
                status=status.HTTP_403_FORBIDDEN
            )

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

    # PATCH: Partial update / Soft delete
    def patch(self, request, pk):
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
        #         {"error": f"SubTask with ID {pk} not found."},
        #         status=status.HTTP_404_NOT_FOUND
        #     )

        profile_name = self.get_profile_name(request.user)

        # Soft delete
        if request.data.get('action') == 'delete':
            if not self.has_delete_permission(request.user, subtask):
                return Response(
                    {"error": "You do not have permission to delete this SubTask."},
                    status=status.HTTP_403_FORBIDDEN
                )

            subtask.is_deleted = True
            subtask.modified_by = request.user
            subtask.save(update_fields=['is_deleted', 'modified_by', 'modified_at'])

            return Response(
                {"message": "SubTask deleted successfully."},
                status=status.HTTP_200_OK
            )

        if not self.has_modify_permission(request.user, subtask):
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



    


















