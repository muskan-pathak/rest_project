from rest_framework import serializers
from .models import User, Profile, Client, Project,ProjectAttachment,ProjectTask,TaskComment,ProjectType,ProjectStatus,TaskStatus,ProjectMapping
from .utils import generate_unique_username,send_team_leader_project_email
from django.db import transaction

class ProfileIdOrNameField(serializers.RelatedField): 
    def to_internal_value(self, data):
        if isinstance(data, bool):
            raise serializers.ValidationError(
                "Enter a valid profile ID or profile name."
            )

        if isinstance(data, int) or (
            isinstance(data, str) and data.strip().isdigit()
        ):
            try:
                return Profile.objects.get(pk=int(data))
            except Profile.DoesNotExist:
                raise serializers.ValidationError(
                    "Profile with this ID does not exist."
                )

        if isinstance(data, str) and data.strip():
            profile = Profile.objects.filter(
                name__iexact=data.strip()
            ).first()

            if profile is not None:
                return profile

            raise serializers.ValidationError(
                "Profile with this name does not exist."
            )

        raise serializers.ValidationError(
            "Enter a valid profile ID or profile name."
        )

    def to_representation(self, value):
        return value.pk


class UserSerializer(serializers.ModelSerializer):
    profile = serializers.PrimaryKeyRelatedField(
    queryset=Profile.objects.all(),required=True,allow_null=False,
    error_messages={
        'does_not_exist': 'Profile with ID "{pk_value}" does not exist. Please enter a valid profile ID.'
    })
    username = serializers.CharField(required=False, allow_blank=False)
    profile_details = serializers.SerializerMethodField(read_only=True)    
    gender = serializers.CharField(required=False,allow_blank=True,allow_null=True)
    blood_group = serializers.CharField( required=False,allow_blank=True,allow_null=True)
    status = serializers.CharField(required=False,allow_blank=True,allow_null=True)
    created_by = serializers.SerializerMethodField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    modified_by = serializers.SerializerMethodField(read_only=True)
    modified_at = serializers.DateTimeField(read_only=True)
    # user_name = serializers.CharField(required=False,allow_blank=True,allow_null=True)

    class Meta:
        model = User
        fields = ['id','first_name','last_name','email','username','password', 'profile',
        'profile_details','date_of_birth','gender', 'nationality','image','blood_group',
        'phone','permanent_address','current_address','emergency_contact_name','emergency_contact_number',
        'emergency_contact_relationship','status','created_by','created_at','modified_by','modified_at',]
    
        extra_kwargs = {
            'email': {'required': True,'allow_blank': False,},
            'password': {
            'required': False,
            'write_only': True,
        },
    }

    # def validate_profiles(self, value):
    #     value = value.strip()

    #     for option, _label in User.Profile_Choices: # for case insensitivity like developer becomes Developer
    #         if value.casefold() == option.casefold():
    #             return option
    #     return value

    def validate(self, attrs):
        request = self.context.get('request')
        if self.instance and request:
            user = request.user
            is_admin = (
                user.profile is not None
                and user.profile.name.strip().casefold()
                in ['admin', 'super admin']
            )
            restricted_fields = [
                'profile',
                'email',
                'username',
                'status'
            ]
            if not is_admin:
                for field in restricted_fields:
                    if field in self.initial_data:
                        raise serializers.ValidationError({
                            field: f"You are not allowed to update {field}."
                        })

        return attrs
    def get_profile_details(self, obj):
        if obj.profile is None:
            return None
        return {
            'id': obj.profile.id,
            'name': obj.profile.name,
            'is_default': obj.profile.is_default,
        }
    def create(self, validated_data):
        profile = validated_data.pop('profile', None)
        email = validated_data['email']
        validated_data['username'] = generate_unique_username(email)

        if profile is None:
            profile = Profile.objects.filter(is_default=True).first()

        user = User(**validated_data)
        user.profile = profile
        user.set_password(f"{email.split('@')[0]}@123")
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attribute, value in validated_data.items():
            setattr(instance, attribute, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance

    def get_created_by(self, obj):
        if obj.created_by is None:
            return None

        return {
            'id': obj.created_by.id,
            'first_name': obj.created_by.first_name,
            'last_name': obj.created_by.last_name,
            'email': obj.created_by.email,
            'profile': {
                'id': obj.created_by.profile.id,
                'name': obj.created_by.profile.name,
                'is_default': obj.created_by.profile.is_default

            } if obj.created_by.profile else None
        }

    def get_modified_by(self, obj):
        if obj.modified_by is None:
            return None
        return {
            'id': obj.modified_by.id,
            'first_name': obj.modified_by.first_name,
            'last_name': obj.modified_by.last_name,
            'email': obj.modified_by.email,
            'profile': {
                'id': obj.modified_by.profile.id,
                'name': obj.modified_by.profile.name,
                'is_default': obj.modified_by.profile.is_default
            } if obj.modified_by.profile else None
        }

    def to_internal_value(self, data):
        if 'profile' in data:
            profile_id = data['profile']
            if isinstance(profile_id, bool) or not isinstance(profile_id, int):
                raise serializers.ValidationError({
                    'profile': f'Profile with ID "{profile_id}" does not exist. Please enter a valid profile ID.'
                })
        return super().to_internal_value(data)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request and request.method == 'POST':
            data.pop('modified_by', None)
            data.pop('modified_at', None)

        if instance.modified_by is None:
            data.pop('modified_by', None)
            data.pop('modified_at', None)
        return data
    # def to_representation(self, instance):
    #     data = super().to_representation(instance)

    #     if (
    #         instance.profile
    #         and instance.profile.name.strip().casefold() == 'client'
    #     ):
    #         return {
    #             'id': data['id'],
    #             'first_name': data['first_name'],
    #             'last_name': data['last_name'],
    #             'address': data['permanent_address'],
    #             'nationality': data['nationality'],
    #             'phone': data['phone'],
    #             'email': data['email'],
    #             'profile': {
    #                 'id': instance.profile.id,
    #                 'name': instance.profile.name,
    #             },
    #             'status': data['status'],
    #             'created_at': data['created_at'],
    #             'created_by': data['created_by'],
    #             'modified_at': data['modified_at'],
    #             'modified_by': data['modified_by'],
    #         }

    #     return data



class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = ['id', 'name', 'is_default']
        read_only_fields = ['is_default']

    SYSTEM_PROFILES = ['Super Admin','Admin','Manager','Team Leader','Developer','Human Resource','Client',]  

    def validate_name(self, value):

    # Check original input type
        raw_name = self.initial_data.get('name')

        if not isinstance(raw_name, str):
            raise serializers.ValidationError(
                "Profile name must be a string."
            )

        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Profile name cannot be empty."
            )

        if not value.replace(" ", "").isalpha():
            raise serializers.ValidationError(
                "Profile name must contain only alphabets."
            )

        queryset = Profile.objects.filter(name__iexact=value)

        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise serializers.ValidationError(
                "A profile with this name already exists."
            )

        return value
    # def validate_name(self, value):
    #     value = value.strip()

    #     if not value:
    #         raise serializers.ValidationError(
    #             "Profile name cannot be empty."
    #         )

    #     queryset = Profile.objects.filter(name__iexact=value)

    #     if self.instance:
    #         queryset = queryset.exclude(pk=self.instance.pk)

    #     if queryset.exists():
    #         raise serializers.ValidationError(
    #             "A profile with this name already exists."
    #         )

    #     return value

    def create(self, validated_data):
        name = validated_data['name']

        validated_data['is_default'] = (
            name.casefold() in
            [profile.casefold() for profile in self.SYSTEM_PROFILES]
        )

        return Profile.objects.create(**validated_data)



class ProjectTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectType
        fields = ['id', 'name', 'is_default']
        read_only_fields = ['id', 'is_default']
    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError(
                "Project type name cannot be empty."
            )

        # Standardize name
        value = value.title().replace('Ai', 'AI')
        queryset = ProjectType.objects.filter(name__iexact=value)
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "A project type with this name already exists."
            )
        return value

    def create(self, validated_data):
        validated_data['is_default'] = False
        return ProjectType.objects.create(**validated_data)

class ProjectStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectStatus
        fields = ['id', 'name', 'is_default']
        read_only_fields = ['id', 'is_default']

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError(
                "Project status name cannot be empty."
            )
        # Standardize name
        value = value.title().replace('Ai', 'AI')
        queryset = ProjectStatus.objects.filter(name__iexact=value)
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "A project status with this name already exists."
            )
        return value

    def create(self, validated_data):
        validated_data['is_default'] = False
        return ProjectStatus.objects.create(**validated_data)

class TaskStatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskStatus
        fields = ['id', 'name', 'is_default']
        read_only_fields = ['id', 'is_default']

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError(
                "Task status name cannot be empty."
            )
        value = value.title()
        queryset = TaskStatus.objects.filter(name__iexact=value)
        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "A task status with this name already exists."
            )
        return value

    def create(self, validated_data):
        validated_data['is_default'] = False
        return TaskStatus.objects.create(**validated_data)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        required = False
    )
class SendOTPSerializer(serializers.Serializer):  # validate krega email ko
    email = serializers.EmailField()


class VerifyOTPSerializer(serializers.Serializer): # email and otp dono ko validate krega
    email = serializers.EmailField()
    otp = serializers.CharField(
        min_length=6,
        max_length=6,
        trim_whitespace=False
    )


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()

class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()  # jiska password reset krna h uska email
    otp = serializers.RegexField(regex=r'^\d{6}$')
    new_password = serializers.CharField(
        write_only=True,  # new password api mai show nhi hoga
        min_length=8,
        trim_whitespace=False
    )

class ClientSerializer(serializers.ModelSerializer):
    created_by = serializers.SerializerMethodField()
    modified_by = serializers.SerializerMethodField()
    email = serializers.EmailField(
        required=True,
        allow_blank=False,
        allow_null=False
    )

    class Meta:
        model = Client
        fields = ['id','first_name','last_name','address','country','contact_number','email',
                  'status','created_at','created_by','modified_at','modified_by',]
 
        read_only_fields = ['id','created_at','created_by','modified_at','modified_by',]     

    def validate_status(self, value):
        if not isinstance(value, str):
            return value

        value = value.strip().casefold()

        for choice_value, choice_label in Client.STATUS_CHOICES:
            if value == choice_value.casefold():
                return choice_value

        raise serializers.ValidationError(
            "Status must be Active or Inactive."
        )
    
    def get_created_by(self, obj):
        if obj.created_by is None:
            return None
        profile = None
        if obj.created_by.profile is not None:
            profile = {
                'id': obj.created_by.profile.id,
                'name': obj.created_by.profile.name
            }

        return {
            'id': obj.created_by.id,
            'first_name': obj.created_by.first_name,
            'last_name': obj.created_by.last_name,
            'email': obj.created_by.email,
            'profile': profile
        }

    def get_modified_by(self, obj):
        if obj.modified_by is None:
            return None
        profile = None
        if obj.modified_by.profile is not None:
            profile = {
                'id': obj.modified_by.profile.id,
                'name': obj.modified_by.profile.name
            }
        return {
            'id': obj.modified_by.id,
            'first_name': obj.modified_by.first_name,
            'last_name': obj.modified_by.last_name,
            'email': obj.modified_by.email,
            'profile': profile
        }

class ProjectSerializer(serializers.ModelSerializer):
    manager = serializers.IntegerField(write_only=True)
    project_type = serializers.PrimaryKeyRelatedField(queryset=ProjectType.objects.all(),
    required=False,allow_null=True)
    project_status = serializers.PrimaryKeyRelatedField(
        queryset=ProjectStatus.objects.all(),
        required=False,
        allow_null=True
    )
 
    attachments = serializers.SerializerMethodField(read_only=True)
    created_by = serializers.SerializerMethodField()
    modified_by = serializers.SerializerMethodField()

    new_attachments = serializers.ListField( # list field  use so that multiple file  can be uploaded
        child=serializers.FileField(), 
        required=False,
        write_only=True
    )

    delete_attachment_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        write_only=True
    )
    class Meta:
        model = Project
        fields = ['id','project_title','project_type','description','attachments','project_status',
                  'client','client_user','manager','start_date','date_of_completion','created_at','created_by','modified_at','modified_by',
                  'new_attachments','delete_attachment_ids', ] 
       
        read_only_fields = ['id','start_date','created_at','created_by','modified_at','modified_by','attachments',]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request and request.method == 'POST':
            data.pop('modified_by', None)
            data.pop('modified_at', None)
        # Project Type details
        data['project_type'] = {
            "id": instance.project_type.id,
            "name": instance.project_type.name,
            "is_default": instance.project_type.is_default
        } if instance.project_type else None

        # Project Status details
        data['project_status'] = {
            "id": instance.project_status.id,
            "name": instance.project_status.name,
            "is_default": instance.project_status.is_default
        } if instance.project_status else None

        # Client details
        if instance.client is None:
            data['client'] = None
        else:
            data['client'] = {
                "id": instance.client.id,
                "first_name": instance.client.first_name,
                "last_name": instance.client.last_name,
                "email": instance.client.email
            }

        # Client User details
        if instance.client_user is None:
            data['client_user'] = None
        else:
            data['client_user'] = {
                "id": instance.client_user.id,
                "first_name": instance.client_user.first_name,
                "last_name": instance.client_user.last_name,
                "email": instance.client_user.email,
                "profile": {
                    "id": instance.client_user.profile.id,
                    "name": instance.client_user.profile.name,
                    "is_default": instance.client_user.profile.is_default
                } if instance.client_user.profile else None
            }

        # Manager details
        if instance.manager is None:
            manager_data = None
        else:
            manager_data = {
                "id": instance.manager.id,
                "first_name": instance.manager.first_name,
                "last_name": instance.manager.last_name,
                "email": instance.manager.email,
                "profile": {
                    "id": instance.manager.profile.id,
                    "name": instance.manager.profile.name,
                    "is_default": instance.manager.profile.is_default
                } if instance.manager.profile else None
            }
            # manager_data = {
            #     "id": instance.manager.id,
            #     # "profile_id": instance.manager.profile.id if instance.manager.profile else None,
            #     "profile": {
            #             "id": instance.manager.profile.id,
            #             "name": instance.manager.profile.name,
            #             "is_default": instance.manager.profile.is_default
            #         } if instance.manager.profile else None,
            #     "first_name": instance.manager.first_name,
            #     "last_name": instance.manager.last_name,
            #     "email": instance.manager.email
            # }

        ordered_data = {}

        for key, value in data.items():
            ordered_data[key] = value

            if key == 'client_user':
                ordered_data['manager'] = manager_data

        return ordered_data

    # def to_representation(self, instance):
    #     data = super().to_representation(instance)

    #     # Project Type details
    #     data['project_type'] = {
    #         "id": instance.project_type.id,
    #         "name": instance.project_type.name
    #     } if instance.project_type else None

    #     # Project Status details
    #     data['project_status'] = {
    #         "id": instance.project_status.id,
    #         "name": instance.project_status.name
    #         } if instance.project_status else None
    #                             # Client details
    #                             if instance.client is None:
    #                                 data['client'] = None
    #                             else:
    #                                 data['client'] = {
    #                                     "id": instance.client.id,
    #                                     "first_name": instance.client.first_name,
    #                                     "last_name": instance.client.last_name,
    #                                     "email": instance.client.email
    #                                 }
    #     # Client User details
    #     if instance.client_user is None:
    #         data['client_user'] = None
    #     else:
    #         data['client_user'] = {
    #             "id": instance.client_user.id,
    #             "first_name": instance.client_user.first_name,
    #             "last_name": instance.client_user.last_name,
    #             "email": instance.client_user.email,
    #             "profile": {
    #                 "id": instance.client_user.profile.id,
    #                 "name": instance.client_user.profile.name
    #             } if instance.client_user.profile else None
    #         }
    #     # Manager details
    #     if instance.manager is None:
    #         manager_data = None
    #     else:
    #         manager_data = {
    #             "id": instance.manager.id,
    #             "profile_id": instance.manager.profile.id if instance.manager.profile else None,
    #             "first_name": instance.manager.first_name,
    #             "last_name": instance.manager.last_name,
    #             "email": instance.manager.email
    #         }
    #     ordered_data = {}
    #     for key, value in data.items():
    #         ordered_data[key] = value

    #         if key == 'client_user':
    #             ordered_data['manager'] = manager_data

    #     return ordered_data
    #     # if instance.manager is None:
    #     #     data['manager'] = None
    #     # else:
    #     #     data['manager'] = {
    #     #         "id": instance.manager.id,
    #     #         "profile_id": instance.manager.profile.id if instance.manager.profile else None,
    #     #         "first_name": instance.manager.first_name,
    #     #         "last_name": instance.manager.last_name,
    #     #         "email": instance.manager.email
    #     #     }

    #     # return data

    def validate_project_title(self, value):
        if value and value.strip():
            projects= Project.objects.filter(project_title__iexact=value.strip())
            if self.instance:
                projects= projects.exclude(pk= self.instance.pk)
            if projects.exists():
                raise serializers.ValidationError("A project with this title already exists.")
        return value
    
    def validate(self, attrs):
        # Manager field-level permission
        request = self.context.get('request')
        if self.instance is not None and request:
            user = request.user
            profile_name = (
                user.profile.name.strip().casefold()
                if user.profile else ""
            )
            if profile_name == 'manager':
                allowed_fields = {
                    'description',
                    'project_status',
                    'new_attachments'
                }

                submitted_fields = set(self.initial_data.keys())

                restricted_fields = submitted_fields - allowed_fields

                if restricted_fields:
                    raise serializers.ValidationError({
                        field: "Manager is not allowed to update this field."
                        for field in sorted(restricted_fields)
                    })
        required_fields = ['project_title', 'manager']
        for field in required_fields:
            if self.instance is not None and field not in attrs:
                continue

            value = attrs.get(field)

            if value is None:
                raise serializers.ValidationError({
                    field: f'{field} is required.'
                })

            if field == 'project_title' and not value.strip():
                raise serializers.ValidationError({
                    field: f'{field} is required.'
                })

            # if field in ['project_title', 'project_type'] and not value.strip():
            #     raise serializers.ValidationError({
            #         field: f'{field} is required.'
            #     })

        
        client = attrs.get('client')
        client_user = attrs.get('client_user')
        # Both cannot be selected together
        if client is not None and client_user is not None:
            raise serializers.ValidationError({
                'error': 'Please provide either client or client_user, not both.'
            })
        # Client validation
        if client is not None:
            if client.status != 'Active':
                raise serializers.ValidationError({
                    'client': 'Client is not active.'
                })
        # Client User validation
        if client_user is not None:
            if client_user.status != 'Active':
                raise serializers.ValidationError({
                    'client_user': 'Client user is not active.'
                })

            if (
                client_user.profile is None
                or client_user.profile.name.strip().casefold() != 'client'
            ):
                raise serializers.ValidationError({
                    'client_user': 'Only users with Client profile can be selected.'
                })

        # client = attrs.get('client')
        # if client is not None and client.status != 'Active':
        #     raise serializers.ValidationError({
        #         'client': 'Client is not active.'
        #     })
        # # Client and Client User cannot be selected together
        # if client is not None and client_user is not None:
        #     raise serializers.ValidationError({
        #         'error': 'Please provide either client or client_user, not both.'
        #     })

        # client_user = attrs.get('client_user')

        # if client_user is not None:
        #     if client_user.status != 'Active':
        #         raise serializers.ValidationError({
        #             'client_user': 'Client user is not active.'
        #         })

        #     if (
        #         client_user.profile is None
        #         or client_user.profile.name.strip().casefold() != 'client'
        #     ):
        #         raise serializers.ValidationError({
        #             'client_user': 'Only users with Client profile can be selected.'
        #         })

        # client_user = attrs.get('client_user')

        # if client_user is not None:

        #             if client_user.status != 'Active':
        #                 raise serializers.ValidationError({
        #                     'client_user': 'Client user is not active.'
        #                 })

        #             if (
        #                 client_user.profile is None
        #                 or client_user.profile.name.casefold() != 'client'
        #             ):
        #                 raise serializers.ValidationError({
        #                     'client_user': 'Only users with Client profile can be selected.'
        #                 })
        manager_id = attrs.get('manager')
        if manager_id is not None:
            try:
                manager = User.objects.get(id=manager_id)
            except User.DoesNotExist:
                raise serializers.ValidationError({
                    'error': f'Manager with ID {manager_id} does not exist.'
                })

            if manager.status != 'Active':
                raise serializers.ValidationError({
                    'error': f'Manager with ID {manager_id} is not active.'
                })

            if manager.profile is None or manager.profile.name.strip().casefold() != 'manager':
                raise serializers.ValidationError({
                    'error': 'Only users with Manager profile can be assigned as project manager.'
                })

            attrs['manager'] = manager
        end= attrs.get('date_of_completion')
        if end:
            from datetime import date
            start= self.instance.start_date if self.instance and self.instance.start_date else date.today()
            if end < start:
                raise serializers.ValidationError({'date_of_completion': 'date_of_completion cannot be before start_date.'})


        return attrs

    def get_created_by(self, obj):
        if obj.created_by is None:
            return None
        profile = None
        if obj.created_by.profile is not None:
            profile = {
                'id': obj.created_by.profile.id,
                'name': obj.created_by.profile.name,
                'is_default': obj.created_by.profile.is_default
            }

        return {
            'id': obj.created_by.id,
            'first_name': obj.created_by.first_name,
            'last_name': obj.created_by.last_name,
            'email': obj.created_by.email,
            'profile': profile
            
        }

    def get_modified_by(self, obj):
        if obj.modified_by is None:
            return None
        profile = None
        if obj.modified_by.profile is not None:
            profile = {
                'id': obj.modified_by.profile.id,
                'name': obj.modified_by.profile.name,
                'is_default': obj.modified_by.profile.is_default
            }

        return {
            'id': obj.modified_by.id,
            'first_name': obj.modified_by.first_name,
            'last_name': obj.modified_by.last_name,
            'email': obj.modified_by.email,
            'profile': profile
        }

    def get_attachments(self, obj):
        attachments = obj.attachments.all() # get all attachment of current project

        if not attachments.exists():
            return None

        return ProjectAttachmentSerializer(
            attachments,
            many=True,
            context=self.context
        ).data # serializer ke serialized output ko access krne ke liye

    @transaction.atomic # database transaction ko ensure krne ke liye ki agar koi error aata h to sab changes rollback ho jaye
    def create(self, validated_data):
        new_attachments = validated_data.pop('new_attachments', [])
        validated_data.pop('delete_attachment_ids', [])

        request = self.context.get('request')
        user = request.user if request else None

        project = Project.objects.create(
            created_by=user,
            modified_by=user,
            **validated_data #** dictionary unpacking
        )

        for file in new_attachments:
            ProjectAttachment.objects.create(
                project=project,
                file=file,
                file_name=file.name,
                # uploaded_by=user,
                # modified_by=user
            )

        return project

    @transaction.atomic
    def update(self, instance, validated_data):
        new_attachments = validated_data.pop('new_attachments', [])
        delete_attachment_ids = validated_data.pop(
            'delete_attachment_ids', []
        )
        request = self.context.get('request')
        user = request.user if request else None
        # Delete existing attachments
        if delete_attachment_ids:
            profile_name = (
                user.profile.name.strip().casefold()
                if user and user.profile else ""
            )
            # Manager cannot delete existing attachments
            if profile_name == 'manager':
                raise serializers.ValidationError({
                    'delete_attachment_ids':
                    'Managers are not allowed to delete existing attachments.'
                })
            # Check that attachment IDs belong to this project
            attachments_to_delete = instance.attachments.filter(
                id__in=delete_attachment_ids
            )
            found_ids = set(
                attachments_to_delete.values_list('id', flat=True)
            )
            requested_ids = set(delete_attachment_ids)
            if found_ids != requested_ids:
                raise serializers.ValidationError({
                    'delete_attachment_ids':
                    'One or more attachment IDs do not belong to this project.'
                })
            attachments_to_delete.delete()
        # Update project fields
        for attribute, value in validated_data.items():
            setattr(instance, attribute, value)
        instance.modified_by = user
        instance.save()

        # Add new attachments
        for file in new_attachments:
            ProjectAttachment.objects.create(
                project=instance,
                file=file,
                file_name=file.name
            )

        return instance

    

    # @transaction.atomic
    # def update(self, instance, validated_data):
    #     new_attachments = validated_data.pop('new_attachments', []) # new attachment retrieve kr rhe h
    #     delete_attachment_ids = validated_data.pop(
    #         'delete_attachment_ids', []
    #     )
    #     request = self.context.get('request')
    #     user = request.user if request else None
    #     if delete_attachment_ids:
    #         profile_name = (
    #             user.profile.name.strip().casefold()
    #             if user and user.profile else ""
    #         )
    #         if profile_name == 'manager':
    #             raise serializers.ValidationError({
    #                 'delete_attachment_ids':
    #                 'Managers are not allowed to delete existing attachments.'
    #             })
    #         attachments_to_delete = instance.attachments.filter(
    #             id__in=delete_attachment_ids
    #         )

    #     # Check that requested attachment IDs belong to this project
    #     # if delete_attachment_ids: # check kr rhe h ki delete_attachment_ids empty h ya nhi
    #     #     attachments_to_delete = instance.attachments.filter(
    #     #         id__in=delete_attachment_ids
    #     #     )

    #     #     found_ids = set(
    #     #         attachments_to_delete.values_list('id', flat=True)
    #     #     )
    #     #     requested_ids = set(delete_attachment_ids)

    #     #     if found_ids != requested_ids:
    #     #         raise serializers.ValidationError({
    #     #             'delete_attachment_ids':
    #     #             'One or more attachment IDs do not belong to this project.'
    #     #         })

    #     #     attachments_to_delete.delete()

    #     # Update project fields
    #     for attribute, value in validated_data.items():
    #         setattr(instance, attribute, value)

    #     instance.modified_by = user
    #     instance.save()

    #     # Add new attachments
    #     for file in new_attachments:
    #         ProjectAttachment.objects.create(
    #             project=instance,
    #             file=file,
    #             file_name=file.name,
    #             # uploaded_by=user,
    #             # modified_by=user
    #         )

    #     return instance


class ProjectAttachmentSerializer(serializers.ModelSerializer):
    # uploaded_by = serializers.SerializerMethodField()
    # modified_by = serializers.SerializerMethodField()
    class Meta:
        model = ProjectAttachment
        fields = ['id', 'file', 'file_name']

        read_only_fields = ['id']

class ProjectMappingSerializer(serializers.ModelSerializer):
    # project = serializers.PrimaryKeyRelatedField(
    #     queryset=Project.objects.filter(is_deleted=False),
    #     required=True
    # )
    project = serializers.IntegerField(source='project_id',required=True)
    team_leaders = serializers.ListField(child=serializers.IntegerField(),
    required=True,allow_empty=False,error_messages={
        'empty': 'Team Leader is required.',
        'required': 'Team Leader is required.'
    })
    # team_leaders = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(status='Active'),many=True,
    #     required=True,allow_empty=False)
    class Meta:
        model = ProjectMapping
        fields = ['id','project','team_leaders']

    def validate_project(self, value):
        try:
            project = Project.objects.get(
                id=value,
                is_deleted=False
            )
        except Project.DoesNotExist:
            raise serializers.ValidationError(
                f"Project with ID {value} does not exist."
            )

        # request = self.context.get('request')
        # user = request.user
        request = self.context.get('request')

        if not request:
            raise serializers.ValidationError(
                "Request context is required."
            )
        user = request.user
        profile_name = (
            user.profile.name.strip().casefold()
            if user.profile else ""
        )
        if profile_name != 'manager':
            raise serializers.ValidationError(
                "Only Manager can create project mapping."
            )
        if project.manager_id != user.id:
            raise serializers.ValidationError(
                "You are not assigned to this project."
            )
        return project.id

    def validate_team_leaders(self, value):
        team_leader_objects = []
        for user_id in value:
            try:
                user = User.objects.get(
                    id=user_id,
                    status='Active'
                )
            except User.DoesNotExist:
                raise serializers.ValidationError(
                    f"Team Leader with ID {user_id} does not exist or is inactive."
                )
            profile_name = (
                user.profile.name.strip().casefold().replace(" ", "")
                if user.profile else ""
            )
            if profile_name != "teamleader":
                raise serializers.ValidationError(
                    f"User with ID {user_id} is not a Team Leader."
                )
            team_leader_objects.append(user)
        return team_leader_objects

    def to_representation(self, instance):
        project = instance.project
        project_type = (
            {
                'id': project.project_type.id,
                'name': project.project_type.name,
                'is_default': project.project_type.is_default
            }
            if project.project_type else None
        )
        project_status = (
            {
                'id': project.project_status.id,
                'name': project.project_status.name,
                'is_default': project.project_status.is_default
            }
            if project.project_status else None
        )
        team_leaders = []
        for user in instance.team_leaders.select_related('profile').all():
            profile = (
                {
                    'id': user.profile.id,
                    'name': user.profile.name,
                    'is_default': user.profile.is_default
                }
                if user.profile else None
            )
            team_leaders.append({
                'id': user.id,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'email': user.email,
                'profile': profile
            })
        return {
            'id': instance.id,
            'project': {
                'id': project.id,
                'project_title': project.project_title,
                'description': project.description,
                'project_type': project_type,
                'project_status': project_status,
                'start_date': project.start_date,
                'date_of_completion': project.date_of_completion
            },
            'team_leaders': team_leaders
        }

    # def to_representation(self, instance):
    #     return {
    #         'id': instance.id,
    #         'project': instance.project_id,
    #         'team_leaders': list(
    #             instance.team_leaders.values_list('id', flat=True)
    #         )
    #     }


    # def validate_team_leaders(self, value):
    #     team_leader_objects = []
    #     invalid_ids = []
    #     for user_id in value:
    #         try:
    #             user = User.objects.get(
    #                 id=user_id,
    #                 status='Active'
    #             )
    #         except User.DoesNotExist:
    #             raise serializers.ValidationError(
    #                 f"Team Leader with ID {user_id} does not exist or is inactive."
    #             )
    #         profile_name = (
    #             user.profile.name.strip().casefold().replace(" ", "")
    #             if user.profile else ""
    #         )
    #         if profile_name != "teamleader":
    #             raise serializers.ValidationError(
    #                 f"User with ID {user_id} is not a Team Leader."
    #             )
    #         team_leader_objects.append(user)
    #     return team_leader_objects
    # def validate_project(self, value):
    #     request = self.context.get('request')
    #     if not request:
    #         raise serializers.ValidationError(
    #             "Request context is required."
    #         )
    #     user = request.user
    #     profile_name = (
    #         user.profile.name.strip().casefold()
    #         if user.profile else ""
    #     )
    #     if profile_name != 'manager':
    #         raise serializers.ValidationError(
    #             "Only Manager can create project mapping."
    #         )

    #     if value.manager_id != user.id:
    #         raise serializers.ValidationError(
    #             "You are not assigned to this project."
    #         )

    #     return value

    # def validate_team_leaders(self, value):
    #     invalid_ids = []
    #     for user in value:
    #         profile_name = (
    #             user.profile.name.strip().casefold().replace(" ", "")
    #             if user.profile else ""
    #         )
    #         if (
    #             profile_name != "teamleader"
    #             or user.status != "Active"
    #         ):
    #             invalid_ids.append(user.id)
    #     if invalid_ids:
    #         raise serializers.ValidationError({
    #             "invalid_team_leader_ids": invalid_ids,
    #             "message": "Only active users with Team Leader profile can be selected."
    #         })
    #     return value

    # def validate_team_leaders(self, value):
    #     invalid_ids = []
    #     for user in value:
    #         if (
    #             user.profile is None
    #             or user.profile.name.strip().casefold() != 'team leader'
    #         ):
    #             invalid_ids.append(user.id)

    #     if invalid_ids:
    #         raise serializers.ValidationError({
    #             "invalid_team_leader_ids": invalid_ids,
    #             "message": "Only users with Team Leader profile can be selected."
    #         })

    #     return value

    @transaction.atomic
    def create(self, validated_data):
        team_leaders = validated_data.pop('team_leaders')
        mapping = ProjectMapping.objects.create(**validated_data)
        mapping.team_leaders.set(team_leaders)
        manager = self.context['request'].user
        transaction.on_commit(
            lambda: send_team_leader_project_email(
                mapping.id,
                manager.id
            )
        )
        return mapping



class ProjectTaskSerializer(serializers.ModelSerializer):
    project = serializers.PrimaryKeyRelatedField(    # Input mein ID accept hongi
        queryset=Project.objects.all(),required=True)

    assign_by = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),required=True)

    assign_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),required=True )

    title = serializers.CharField(required=True,allow_blank=False,allow_null=False)
    description = serializers.CharField(required=True,allow_blank=False,allow_null=False) 
    # status = serializers.CharField(required=False)
    # status = serializers.PrimaryKeyRelatedField(queryset=TaskStatus.objects.all(),required=False,allow_null=True)
    status = serializers.PrimaryKeyRelatedField(queryset=TaskStatus.objects.all(),
    required=False,allow_null=True,
    error_messages={
        'incorrect_type': 'Status must be an integer ID.',
        'does_not_exist': 'Task Status with ID "{pk_value}" does not exist. Please enter a valid status ID.'
    }
)
    updated_at = serializers.DateTimeField(
    source='modified_at',
    read_only=True)
    updated_by = serializers.SerializerMethodField(read_only=True)
    class Meta:
        model = ProjectTask
        fields = ['id','title','description','status','deadline_date',
                  'completion_date','is_deleted','project','assign_by','assign_to',
                  'created_at','created_by','updated_at','updated_by',]
            
        read_only_fields = ['id','is_deleted','created_at','created_by',
                            'updated_at','updated_by',]
     

    def validate_title(self, value):  # Title validation
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Task title is required."
            )

        return value

    def validate_description(self, value):  # Description validation
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Task description is required."
            )

        return value

    def validate_assign_by(self, value):
        if value.status != 'Active':
            raise serializers.ValidationError(
                "Inactive user cannot assign a task."
            )
        if (
            value.profile is None
            or value.profile.name.strip().casefold()
            not in ['super admin', 'admin', 'manager', 'team leader']
        ):
            raise serializers.ValidationError(
                "Only Super Admin, Admin, Manager or Team Leader can assign tasks."
            )
        return value

        
    def validate_assign_to(self, value):
        if value.status != 'Active':
            raise serializers.ValidationError(
                "Inactive user cannot be assigned a task."
            )
        profile_name = (
            value.profile.name.strip().casefold().replace(" ", "")
            if value.profile else ""
        )
        if profile_name != 'developer':
            raise serializers.ValidationError(
                "Tasks can only be assigned to a Developer."
            )

        return value


    
    # def validate_assign_by(self, value):    # Assign By validation

    #     if value.status != 'Active':
    #         raise serializers.ValidationError(
    #             "Inactive user cannot assign a task."
    #         )

    #     if (
    #         value.profile is None
    #         or value.profile.name.casefold() not in ['manager', 'team leader']
    #     ):
    #         raise serializers.ValidationError(
    #             "Only Manager or Team Leader can assign tasks."
    #         )

    #     return value

    
    # def validate_status(self, value):  # Status validation
    #     value = value.strip().casefold()
    #     for choice_value, choice_label in ProjectTask.STATUS_CHOICES:
    #         if value == choice_value.casefold():
    #             return choice_value

    #     raise serializers.ValidationError(
    #         "Enter a valid task status."
    #     )

    def validate(self, attrs):
        project = attrs.get(
            'project',
            self.instance.project if self.instance else None
        )
        title = attrs.get(
            'title',
            self.instance.title if self.instance else None
        )

        # Project Start Date validation - only during CREATE
        if not self.instance and project:
            from django.utils import timezone

            if project.start_date and project.start_date > timezone.localdate():
                raise serializers.ValidationError({
                    'project': 'Project start date cannot be after task creation date.'
                })

        # Unique title validation
        if project and title:
            queryset = ProjectTask.objects.filter(
                project=project,title__iexact=title)  

            if self.instance:
                queryset = queryset.exclude(id=self.instance.id)

            if queryset.exists():
                raise serializers.ValidationError({
                    'title': 'This task title already exists in this project.'
                })

        return attrs

    def get_user_details(self, user):
        if not user:
            return None
        return {
            'id': user.id,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'email': user.email,
            'profile': (
                {
                    'id': user.profile.id,
                    'name': user.profile.name,
                    'is_default': user.profile.is_default
                }
                if user.profile else None
            )
        }

    def get_updated_by(self, obj):
        return self.get_user_details(obj.modified_by)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request and request.method == 'POST':
            data.pop('updated_at', None)
            data.pop('updated_by', None)
        # Task Status details
        data['status'] = {
            'id': instance.status.id,
            'name': instance.status.name,
            'is_default': instance.status.is_default
        } if instance.status else None
        # Project details
        if instance.project:
            data['project'] = {
                'id': instance.project.id,
                'project_title': instance.project.project_title,
                'project_type': (
                    instance.project.project_type.name
                    if instance.project.project_type else None
                ),
                'project_status': (
                    instance.project.project_status.name
                    if instance.project.project_status else None
                ),
                'start_date': instance.project.start_date,
                'date_of_completion': instance.project.date_of_completion
            }
        else:
            data['project'] = None

        # Assign By details
        data['assign_by'] = self.get_user_details(instance.assign_by)

        # Assign To details
        data['assign_to'] = self.get_user_details(instance.assign_to)

        # Created By details
        data['created_by'] = self.get_user_details(instance.created_by)

        # Updated By details - only during UPDATE
        if not request or request.method != 'POST':
            data['updated_by'] = self.get_user_details(instance.modified_by)

        return data

    
class TaskCommentSerializer(serializers.ModelSerializer):
    task = serializers.PrimaryKeyRelatedField(
        queryset=ProjectTask.objects.filter(is_deleted=False),required=True )     
    user = serializers.PrimaryKeyRelatedField(read_only=True )
    comment = serializers.CharField(required=True, allow_blank=False,allow_null=False)
    class Meta:
        model = TaskComment
        fields = ['id','task','user','comment']
        read_only_fields = ['id','user']

    def validate_comment(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError(
                "Comment is required."
            )
        return value

    def to_representation(self, instance):
        data = super().to_representation(instance)

        data['task'] = {
            'id': instance.task.id,
            'title': instance.task.title
        }

        data['user'] = {
            'id': instance.user.id,
            'first_name': instance.user.first_name,
            'last_name': instance.user.last_name,
            'email': instance.user.email
        }

        return data






    




    



                    
                    
    










                    
                    
            
                    
                    
                
                  
                    





















