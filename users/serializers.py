from rest_framework import serializers
from .models import User, Profile, Client, Project,ProjectAttachment,ProjectTask,TaskComment,ProjectType,ProjectMapping,ProjectSubTask,Status,ContactInfo,UserAddress
from .utils import generate_unique_username,send_team_leader_project_email,validate_permission_ids
from django.db import transaction
import json
from django.utils import timezone
from django.contrib.auth.models import Permission

class JSONListField(serializers.ListField):
    def to_internal_value(self, data):
        # Raw JSON string or form-data string
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except json.JSONDecodeError:
                raise serializers.ValidationError(
                    "Enter a valid JSON array."
                )
        # Form-data mein list ke andar JSON string
        elif (
            isinstance(data, list)
            and len(data) == 1
            and isinstance(data[0], str)
        ):
            try:
                data = json.loads(data[0])
            except json.JSONDecodeError:
                raise serializers.ValidationError(
                    "Enter a valid JSON array."
                )
        return super().to_internal_value(data)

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

class StrictIntegerField(serializers.IntegerField):
    def to_internal_value(self, data):
        if isinstance(data, str):
            raise serializers.ValidationError(
                "A valid integer is required."
            )
        return super().to_internal_value(data)

class DeveloperPrimaryKeyRelatedField(serializers.PrimaryKeyRelatedField):
    def to_internal_value(self, data):
        pk = self.pk_field.to_internal_value(data)
        try:
            user = self.get_queryset().get(pk=pk)
        except User.DoesNotExist:
            raise serializers.ValidationError(
                f'User with ID "{pk}" does not exist.'
            )
        if user.status != 'Active':
            raise serializers.ValidationError(
                f'User with ID "{pk}" is inactive.'
            )
        profile_name = (
            user.profile.name.strip().casefold().replace(" ", "")
            if user.profile else ""
        )
        if profile_name not in ['developer', 'teamleader']:
            raise serializers.ValidationError(
                "Tasks can only be assigned to Developer or Team Leader users."
            )
        return user

def validate_name_or_integer_id(value, model, field_name):
    # Integer ID
    if isinstance(value, int) and not isinstance(value, bool):
        try:
            return model.objects.get(id=value)
        except model.DoesNotExist:
            raise serializers.ValidationError(
                f"{field_name} with ID {value} does not exist."
            )
    # Name as string
    elif isinstance(value, str):
        value = value.strip()
        if not value or value.isdigit():  #reject numerical string
            raise serializers.ValidationError(
                f"Enter a valid {field_name} name or integer ID."
            )
        try:
            return model.objects.get(name__iexact=value)
        except model.DoesNotExist:
            raise serializers.ValidationError(
                f"{field_name} '{value}' does not exist."
            )
    raise serializers.ValidationError(
        f"{field_name} must be an integer ID or name."
    )

class UserSerializer(serializers.ModelSerializer):
    profile = serializers.JSONField(required=True,allow_null=False,write_only=True )
    profile_permissions = serializers.ListField(
    child=StrictIntegerField(),
    required=False,
    write_only=True,
    allow_empty=True
)
    username = serializers.CharField(required=False,allow_null=True,allow_blank=False,trim_whitespace=True)
    profile_details = serializers.SerializerMethodField(read_only=False)
    contactinfo = JSONListField(child=serializers.DictField(),write_only=True,required=False)
    addresses = JSONListField(child=serializers.DictField(),write_only=True,required=False)      
    # contactinfo = serializers.ListField(child=serializers.DictField(),required=False,write_only=True)
    # addresses = serializers.ListField(child=serializers.DictField(),required=False,write_only=True) 
    address = serializers.SerializerMethodField(read_only=True)
    gender = serializers.CharField(required=False,allow_blank=True,allow_null=True)
    blood_group = serializers.CharField(required=False, allow_blank=True,allow_null=True)
    status = serializers.CharField(required=False, allow_blank=True,allow_null=True )
    created_by = serializers.SerializerMethodField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    modified_by = serializers.SerializerMethodField(read_only=True)
    modified_at = serializers.DateTimeField(read_only=True)
    class Meta:
        model = User
        fields = ['id','username','first_name','last_name','address','password','profile','profile_permissions',
            'contactinfo','addresses','profile_details','date_of_birth', 'gender','nationality',
            'image','blood_group','emergency_contact_name','emergency_contact_number','emergency_contact_relationship',
            'status','created_by','created_at','modified_by', 'modified_at']

        extra_kwargs = {
            'password': {
                'required': False,
                'write_only': True
            }
        }
    def validate_profile(self, value):
        request = self.context.get('request')# form data mai profile id string hoti h
        if (
            request
            and request.content_type
            and request.content_type.startswith('multipart/form-data')
            and isinstance(value, str)
            and value.strip().isdigit()
        ):
            value = int(value)

        return validate_name_or_integer_id(
            value, Profile, "Profile"
        )

    
    def validate_username(self, value):
        queryset = User.objects.filter(
            username__iexact=value
        )

        if self.instance:
            queryset = queryset.exclude(id=self.instance.id)

        if queryset.exists():
            raise serializers.ValidationError("Username must be unique.")
        return value
    
    def validate(self, attrs):
        request = self.context.get('request')
        if 'email' in self.initial_data:
            raise serializers.ValidationError({
                'email': 'Email must be provided inside contactinfo.'
            })
        # profile_permissions is only allowed during User creation.
        if self.instance and 'profile_permissions' in attrs:
            raise serializers.ValidationError({
                'profile_permissions': (
                    'Profile permissions can only be assigned '
                    'during the first User creation.'
                )
            })

        
        # Phone must accept both integer and string
        contactinfo_data = attrs.get('contactinfo', [])
        for index, item in enumerate(contactinfo_data):
            if 'phone' not in item:
                continue
            phone = item['phone']
            if type(phone) is int:
                phone = str(phone)
            elif isinstance(phone, str):
                phone = phone.strip()
            else:
                raise serializers.ValidationError({
                    'contactinfo': {
                        index: {
                            'phone': 'Phone number must be a valid integer or string.'
                        }
                    }
                })
            if not phone.isdigit():
                raise serializers.ValidationError({
                    'contactinfo': {
                        index: {
                            'phone': 'Phone number must contain digits only.'
                        }
                    }
                })
            if len(phone) > 15:
                raise serializers.ValidationError({
                    'contactinfo': {
                        index: {
                            'phone': 'Phone number cannot exceed 15 digits.'
                        }
                    }
                })

            if not phone:
                raise serializers.ValidationError({
                    'contactinfo': {
                        index: {
                            'phone': 'Phone number cannot be empty.'
                        }
                    }
                })

            item['phone'] = phone

        # Phone must be integer
        # contactinfo_data = attrs.get('contactinfo', [])

        # for index, item in enumerate(contactinfo_data):
        #     if 'phone' in item and type(item['phone']) is not int:
        #         raise serializers.ValidationError({
        #             'contactinfo': {
        #                 index: {
        #                     'phone': 'Phone number must be an integer.'
        #                 }
        #             }
        #         })

        # Permission validation
        if self.instance and request:
            user = request.user
            profile_name = (
                user.profile.name.strip().casefold().replace(" ", "")
                if user.profile else ""
            )
            is_admin = profile_name in ['admin', 'superadmin']
            restricted_fields = ['profile','email','username','status']
            if not is_admin:
                for field in restricted_fields:
                    if field in self.initial_data:
                        raise serializers.ValidationError({
                            field: f"You are not allowed to update {field}."
                        })

            if 'password' in self.initial_data and not is_admin:
                raise serializers.ValidationError({
                    'password': "You do not have permission for this."
                })
        # only contactinfo is mandatrory
        if self.instance and request and request.method == 'PUT':
            missing_fields = []

            if 'contactinfo' not in self.initial_data:
                missing_fields.append('contactinfo')

        # PUT: Both keys are mandatory
        # if self.instance and request and request.method == 'PUT':
        #     missing_fields = []
        #     if 'contactinfo' not in self.initial_data:
        #         missing_fields.append('contactinfo')

        #     if 'addresses' not in self.initial_data:
        #         missing_fields.append('addresses')

            if missing_fields:
                raise serializers.ValidationError({
                    field: f'{field} field is required for PUT.'
                    for field in missing_fields
                })
            return attrs

        # PATCH: Existing contact primary validation
        contactinfo_data = attrs.get('contactinfo')
        if contactinfo_data is not None:
            primary_count = {'Email': 0,'Phone': 0 }
            for item in contactinfo_data:
                contact_type = None
                contact_id = item.get('id')
                if item.get('email'):
                    contact_type = 'Email'
                elif item.get('phone'):
                    contact_type = 'Phone'
                elif contact_id and self.instance:
                    contact_type = ContactInfo.objects.filter(
                        id=contact_id,
                        user=self.instance
                    ).values_list(
                        'contact_type',
                        flat=True
                    ).first()

                if not contact_type:
                    continue
                if item.get('is_primary') is True:
                    primary_count[contact_type] += 1
                if (
                    item.get('is_primary') is False
                    and contact_id
                    and self.instance
                ):
                    total_records = ContactInfo.objects.filter(
                        user=self.instance,
                        contact_type=contact_type
                    ).count()
                    if total_records == 1:
                        raise serializers.ValidationError({
                            'contactinfo':
                            f'At least one {contact_type.lower()} must remain primary.'
                        })
            for contact_type, count in primary_count.items():
                if count > 1:
                    raise serializers.ValidationError({
                        'contactinfo':
                        f'Only one primary {contact_type.lower()} is allowed.'
                    })

        # PATCH: Address primary validation
        addresses_data = attrs.get('addresses')
        if self.instance and addresses_data is not None:
            for item in addresses_data:
                address_id = item.get('id')
                if address_id and item.get('is_primary') is False:
                    total_addresses = UserAddress.objects.filter(
                        user=self.instance
                    ).count()
                    current_address = UserAddress.objects.filter(
                        id=address_id,
                        user=self.instance,
                        is_primary=True
                    ).exists()
                    if total_addresses == 1 and current_address:
                        raise serializers.ValidationError({
                            'addresses':
                            'At least one address must remain primary.'
                        })

        
        # CREATE USER
        if not self.instance:

            request = self.context.get('request')

            if not request:
                raise serializers.ValidationError({
                    'profile': 'Request context is required.'
                })

            logged_in_profile = (
                request.user.profile.name.strip()
                .casefold()
                .replace(" ", "")
                if request.user.profile else ""
            )

            selected_profile = attrs.get('profile')

            if not selected_profile:
                raise serializers.ValidationError({
                    'profile': 'Profile is required.'
                })

            selected_profile_name = (
                selected_profile.name.strip()
                .casefold()
                .replace(" ", "")
            )

            # Admin cannot create Admin or Super Admin users.
            if (
                logged_in_profile == 'admin'
                and selected_profile_name in ['admin', 'superadmin']
            ):
                raise serializers.ValidationError({
                    'profile': (
                        'Admin cannot assign Admin or Super Admin '
                        'profile to a user.'
                    )
                })

            # First User creation: permissions must be configured.
            if not selected_profile.permissions_configured:

                if 'profile_permissions' not in attrs:
                    raise serializers.ValidationError({
                        'profile_permissions': (
                            'Permission IDs are required while '
                            'creating the first user for this profile.'
                        )
                    })

                if logged_in_profile not in ['admin', 'superadmin']:
                    raise serializers.ValidationError({
                        'profile_permissions': (
                            'Only Admin or Super Admin can assign '
                            'profile permissions.'
                        )
                    })

                permission_ids = attrs['profile_permissions']

                if len(permission_ids) != len(set(permission_ids)):
                    raise serializers.ValidationError({
                        'profile_permissions': (
                            'Duplicate permission IDs are not allowed.'
                        )
                    })

                permissions = Permission.objects.filter(
                    id__in=permission_ids
                )

                if permissions.count() != len(permission_ids):
                    raise serializers.ValidationError({
                        'profile_permissions': (
                            'One or more permission IDs are invalid.'
                        )
                    })

                # Admin can assign only permissions available in own profile.
                if logged_in_profile == 'admin':

                    admin_permission_ids = set(
                        request.user.profile.permissions.values_list(
                            'id',
                            flat=True
                        )
                    )

                    restricted_ids = [
                        permission_id
                        for permission_id in permission_ids
                        if permission_id not in admin_permission_ids
                    ]

                    if restricted_ids:
                        raise serializers.ValidationError({
                            'profile_permissions': {
                                'restricted_ids': restricted_ids,
                                'message': (
                                    'Admin can assign only permissions '
                                    'available in their own profile.'
                                )
                            }
                        })

                attrs['profile_permissions'] = list(permissions)

            else:

                if 'profile_permissions' in attrs:
                    raise serializers.ValidationError({
                        'profile_permissions': (
                            'Permissions are already configured for '
                            'this profile. Do not send this field.'
                        )
                    })

            # Existing email requirement.
            contactinfo_data = attrs.get('contactinfo', [])

            emails = [
                item.get('email')
                for item in contactinfo_data
                if item.get('email')
            ]

            if not emails:
                raise serializers.ValidationError({
                    'contactinfo': 'Email is required.'
                })
      
        # CREATE USER: Only Email is required
        # if not self.instance:
        #     # Admin cannot assign Admin profile while creating user
        #     request = self.context.get('request')
        #     if request:
        #         logged_in_profile = (
        #             request.user.profile.name.strip().casefold().replace(" ", "")
        #             if request.user.profile else ""
        #         )

        #         selected_profile = attrs.get('profile')
        #         if (
        #             logged_in_profile == 'admin'
        #             and selected_profile
        #             and selected_profile.name.strip().casefold().replace(" ", "") == 'admin'
        #         ):
        #             raise serializers.ValidationError({
        #                 'profile': 'Admin cannot assign Admin profile to a user.'
        #             })
        #     contactinfo_data = attrs.get('contactinfo', [])
        #     emails = [
        #         item.get('email')
        #         for item in contactinfo_data
        #         if item.get('email')
        #     ]
        #     if not emails:
        #         raise serializers.ValidationError({
        #             'contactinfo': 'Email is required.'
        #         })


        # CREATE USER: Email, phone and address required
        # if not self.instance:
        #     contactinfo_data = attrs.get('contactinfo', [])
        #     emails = [
        #         item.get('email')
        #         for item in contactinfo_data
        #         if item.get('email')
        #     ]
        #     phones = [
        #         item.get('phone')
        #         for item in contactinfo_data
        #         if item.get('phone')
        #     ]
        #     addresses_data = attrs.get('addresses', [])
        #     if not emails:
        #         raise serializers.ValidationError({
        #             'contactinfo': 'Email is required.'
        #         })
        #     if not phones:
        #         raise serializers.ValidationError({
        #             'contactinfo': 'Phone number is required.'
        #         })
        #     if not addresses_data:
        #         raise serializers.ValidationError({
        #             'addresses': 'Address is required.'
        #         })
        return attrs     

    def get_profile_details(self, obj):
        if obj.profile is None:
            return None
        return {
            'id': obj.profile.id,
            'name': obj.profile.name,
            'is_default': obj.profile.is_default}
    def get_contactinfo(self, obj):
        return list(
            ContactInfo.objects.filter(
                user=obj
            ).order_by('id').values(
                'id', 'email', 'phone', 'is_primary'
            )
        )

    def get_address(self, obj):
        return list(
            UserAddress.objects.filter(
                user=obj
            ).order_by('id').values('id','address','city','state','country','zipcode','is_primary')     
        )

    @transaction.atomic
    def create(self, validated_data):
        profile = validated_data.pop('profile', None)
        profile_permissions = validated_data.pop(
            'profile_permissions',
            None
)
        contactinfo_data = validated_data.pop('contactinfo', [])
        addresses_data = validated_data.pop('addresses', [])
        password = validated_data.pop('password', None)
        # profile = validated_data.pop('profile', None)
        # contactinfo_data = validated_data.pop('contactinfo', [])
        # addresses_data = validated_data.pop('addresses', [])
        # password = validated_data.pop('password', None)

        # Primary email select karo
        primary_email_data = next(
            (
                item for item in contactinfo_data
                if item.get('email') and item.get('is_primary') is True
            ),
            next(
                (
                    item for item in contactinfo_data
                    if item.get('email')
                ),
                None
            )
        )

        email = (
            primary_email_data.get('email')
            if primary_email_data else None
        )

        if not email:
            raise serializers.ValidationError({
                'contactinfo': 'At least one email is required.'
            })

        if profile is None:
            profile = Profile.objects.filter(
                is_default=True
            ).first()

        if profile is None:
            raise serializers.ValidationError({
                'profile': 'No valid profile was selected.'
            })

        # Lock profile to avoid simultaneous first-user configuration.
        profile = Profile.objects.select_for_update().get(
            pk=profile.pk
        )

        if not profile.permissions_configured:

            if profile_permissions is None:
                raise serializers.ValidationError({
                    'profile_permissions': (
                        'Permission IDs are required for this profile.'
                    )
                })

            # Assign permissions to the Profile.
            profile.permissions.set(profile_permissions)

            profile.permissions_configured = True

            profile.save(
                update_fields=['permissions_configured']
            )

        elif profile_permissions is not None:

            raise serializers.ValidationError({
                'profile_permissions': (
                    'Permissions are already configured for this profile.'
                )
            })

        username = validated_data.pop('username', None)
        user = User(
            username=username,
            **validated_data
        )

        # user = User(**validated_data)
        user.profile = profile
        if password is not None:
            user.set_password(password)
        else:
            user.set_password(f"{email.split('@')[0]}@123")
        user.save()
        # ContactInfo records create
        for item in contactinfo_data:
            data = {
                'email': item.get('email'),
                'phone': item.get('phone'),
                'is_primary': item.get('is_primary', False)
            }

            serializer = ContactInfoSerializer(
                data=data,
                context={
                    **self.context,
                    'user': user
                }
            )

            serializer.is_valid(raise_exception=True)
            serializer.save()

        # ContactInfo records create
        # for item in contactinfo_data:
        #     if item.get('email'):
        #         data = {
        #             'email': item.get('email'),
        #             'is_primary': item.get('is_primary', False)
        #         }
        #         serializer = ContactInfoSerializer(data=data,
        #             context={
        #                 **self.context,
        #                 'user': user
        #             }
        #         )
        #         serializer.is_valid(raise_exception=True)
        #         serializer.save()
        #     if item.get('phone'):
        #         data = {
        #             'phone': item.get('phone'),
        #             'is_primary': item.get('is_primary', False)
        #         }
        #         serializer = ContactInfoSerializer(
        #             data=data,
        #             context={
        #                 **self.context,
        #                 'user': user
        #             }
        #         )
        #         serializer.is_valid(raise_exception=True)
        #         serializer.save()

        # Existing address creation logic
        for item in addresses_data:
            serializer = UserAddressSerializer(
                data=item,
                context={
                    **self.context,
                    'user': user
                }
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
        return user

    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context.get('request')
        current_user = request.user if request else None
        # PUT logic
        if request and request.method == 'PUT':
            password = validated_data.pop('password', None)
            contactinfo_data = validated_data.pop('contactinfo')
            addresses_data = validated_data.pop('addresses',None)
            old_email = instance.email
            has_changes = False
            user_update_fields = []
            for field, value in validated_data.items():
                if getattr(instance, field) != value:
                    setattr(instance, field, value)
                    user_update_fields.append(field)
                    has_changes = True

            if password and not instance.check_password(password):
                instance.set_password(password)
                user_update_fields.append('password')
                has_changes = True

            # contactinfo put
            old_contacts = ContactInfo.objects.filter(user=instance)
            old_primary_ids = set(
                old_contacts.filter(
                    is_primary=True
                ).values_list('id', flat=True)
            )
            submitted_contact_ids = []
            seen_contact_ids = set()
            requested_primary_contacts = {}
            for item in contactinfo_data:
                contact_id = item.get('id')
                if contact_id:
                    if contact_id in seen_contact_ids:
                        raise serializers.ValidationError({
                            'contactinfo': f'Duplicate ContactInfo ID {contact_id}.'
                            })
                    seen_contact_ids.add(contact_id)
                data = {
                    key: value
                    for key, value in item.items()
                    if key not in ['id', 'is_primary']
                }
                if contact_id:
                    contact = ContactInfo.objects.filter(
                        id=contact_id,
                        user=instance
                    ).first()
                    if not contact:
                        raise serializers.ValidationError({
                            'contactinfo': f'ContactInfo ID {contact_id} not found.'
                        })
                    # Contact type change allowed nahi hai
                    if (
                        ('email' in data and contact.contact_type != 'Email')
                        or ('phone' in data and contact.contact_type != 'Phone')
                    ):
                        raise serializers.ValidationError({
                            'contactinfo': 'Email and phone record type cannot be changed.'
                        })
                    serializer = ContactInfoSerializer(instance=contact,data=data,partial=True,context=self.context)
                    serializer.is_valid(raise_exception=True)
                    update_data = serializer.validated_data
                    update_data.pop('contact_type', None)
                    for field, value in update_data.items():
                        setattr(contact, field, value)
                    contact.modified_by = current_user
                    contact.save()
                    has_changes = True
                else:
                    # New record: ID nahi hai toh hamesha create hoga
                    serializer = ContactInfoSerializer(
                        data=data,
                        context={
                            **self.context,
                            'user': instance
                        }
                    )
                    serializer.is_valid(raise_exception=True)
                    contact = serializer.save()
                    has_changes = True

                submitted_contact_ids.append(contact.id)
                if item.get('is_primary') is True:
                    if contact.contact_type in requested_primary_contacts:
                        raise serializers.ValidationError({
                            'contactinfo': f'Only one primary {contact.contact_type.lower()} is allowed.'
                        })
                    requested_primary_contacts[contact.contact_type] = contact.id
            old_contacts.exclude(
                id__in=submitted_contact_ids
            ).delete()
            # Email mandatory, Phone optional
            for contact_type, message in [
                ('Email', 'At least one email is required.'),
                ('Phone', None)
            ]:
                records = ContactInfo.objects.filter(
                    user=instance,
                    contact_type=contact_type
                ).order_by('id')

                if not records.exists():
                    if message:
                        raise serializers.ValidationError({
                            'contactinfo': message
                        })
                    continue

                # Primary select
                selected_id = requested_primary_contacts.get(contact_type)

                if selected_id is None:
                    old_primary = records.filter(
                        id__in=old_primary_ids
                    ).first()

                    if old_primary:
                        selected_id = old_primary.id
                    else:
                        selected_id = records.first().id

                # Exactly one primary
                records.update(
                    is_primary=False,
                    modified_by=current_user
                )

                records.filter(id=selected_id).update(
                    is_primary=True,
                    modified_by=current_user
                )

                has_changes = True

                primary_contact = records.get(id=selected_id)
                ContactInfoSerializer.sync_user_primary(primary_contact)
            # # At least one Email and one Phone mandatory
            # for contact_type, message in [
            #     ('Email', 'At least one email is required.'),
            #     ('Phone', 'At least one phone number is required.')
            # ]:
                records = ContactInfo.objects.filter(
                    user=instance,
                    contact_type=contact_type
                ).order_by('id')

                if not records.exists():
                    raise serializers.ValidationError({
                        'contactinfo': message
                    })
                # Primary select
                selected_id = requested_primary_contacts.get(contact_type)
                if selected_id is None:
                    old_primary = records.filter(
                        id__in=old_primary_ids
                    ).first()

                    if old_primary:
                        selected_id = old_primary.id
                    else:
                        selected_id = records.first().id

                # Exactly one primary 
                records.update(
                    is_primary=False,
                    modified_by=current_user
                )
                records.filter(id=selected_id).update(
                    is_primary=True,
                    modified_by=current_user
                )
                has_changes = True
                primary_contact = records.get(id=selected_id)
                ContactInfoSerializer.sync_user_primary(primary_contact)
            # Primary email change hone par default password update
            new_primary_email = ContactInfo.objects.filter(
                user=instance,
                contact_type='Email',
                is_primary=True
            ).values_list('email', flat=True).first()
            if new_primary_email and new_primary_email != old_email:
                instance.email = new_primary_email
                instance.set_password(
                    f"{new_primary_email.split('@')[0]}@123"
                )
                has_changes = True

            # address put
            if addresses_data is not None:

                old_addresses = UserAddress.objects.filter(user=instance)

                old_primary_address_id = old_addresses.filter(
                    is_primary=True
                ).values_list('id', flat=True).first()

                submitted_address_ids = []
                seen_address_ids = set()
                requested_primary_address_id = None

                # Yahan aapka existing complete address for-loop rahega
                # Address create/update aur primary validation

                # Omitted addresses hard delete
                old_addresses.exclude(
                    id__in=submitted_address_ids
                ).delete()

                remaining_addresses = UserAddress.objects.filter(
                    user=instance
                ).order_by('id')

                if remaining_addresses.exists():

                    if requested_primary_address_id is None:
                        old_primary_address = remaining_addresses.filter(
                            id=old_primary_address_id
                        ).first()

                        if old_primary_address:
                            requested_primary_address_id = old_primary_address.id
                        else:
                            requested_primary_address_id = remaining_addresses.first().id

                    remaining_addresses.update(
                        is_primary=False,
                        modified_by=current_user
                    )

                    remaining_addresses.filter(
                        id=requested_primary_address_id
                    ).update(
                        is_primary=True,
                        modified_by=current_user
                    )

                    has_changes = True

            # # address put
            # if addresses_data is not None:
            #     old_addresses = UserAddress.objects.filter(user=instance)
            #     old_primary_address_id = old_addresses.filter(
            #     is_primary=True
            #     ).values_list('id', flat=True).first()
            #     submitted_address_ids = []
            #     seen_address_ids = set()
            #     requested_primary_address_id = None
            #     for item in addresses_data:
            #         address_id = item.get('id')
            #         if address_id:
            #             if address_id in seen_address_ids:
            #                 raise serializers.ValidationError({
            #                 'addresses': f'Duplicate Address ID {address_id}.'
            #             })
            #             seen_address_ids.add(address_id)
            #         data = {
            #             key: value
            #             for key, value in item.items()
            #             if key not in ['id', 'is_primary']
            #             }
            #         if address_id:
            #             address = UserAddress.objects.filter(
            #                 id=address_id,
            #                 user=instance
            #             ).first()
            #             if not address:
            #                 raise serializers.ValidationError({
            #                 'addresses': f'Address ID {address_id} not found.'
            #             })
            #             serializer = UserAddressSerializer(instance=address,data=data,partial=True,
            #                 context=self.context
            #               )
            #             serializer.is_valid(raise_exception=True)
            #             update_data = serializer.validated_data
            #             for field, value in update_data.items():
            #                 setattr(address, field, value)
            #             address.modified_by = current_user
            #             address.save()
            #         else:
            #         # if id is not present then new record creates
            #             serializer = UserAddressSerializer(
            #             data=data,
            #             context={
            #                 **self.context,
            #                 'user': instance
            #             }
            #         )
            #             serializer.is_valid(raise_exception=True)
            #             address = serializer.save(user=instance)
            #         submitted_address_ids.append(address.id)
            #         if item.get('is_primary') is True:
            #          if requested_primary_address_id is not None:
            #             raise serializers.ValidationError({
            #                 'addresses': 'Only one primary address is allowed.'
            #             })
            #          requested_primary_address_id = address.id
            #         has_changes = True

            
            # # Omitted addresses hard delete
            # old_addresses.exclude(
            #     id__in=submitted_address_ids
            # ).delete()

            # remaining_addresses = UserAddress.objects.filter(
            #     user=instance
            # ).order_by('id')

            # # Primary address select only if address exists
            # if remaining_addresses.exists():

            #     if requested_primary_address_id is None:
            #         old_primary_address = remaining_addresses.filter(
            #             id=old_primary_address_id
            #         ).first()

            #         if old_primary_address:
            #             requested_primary_address_id = old_primary_address.id
            #         else:
            #             requested_primary_address_id = remaining_addresses.first().id

            #     # Exactly one primary address
            #     remaining_addresses.update(
            #         is_primary=False,
            #         modified_by=current_user
            #     )

            #     remaining_addresses.filter(
            #         id=requested_primary_address_id
            #     ).update(
            #         is_primary=True,
            #         modified_by=current_user
            #     )

            #     has_changes = True

            # Omitted addresses hard delete
            # old_addresses.exclude(
            #     id__in=submitted_address_ids
            # ).delete()
            # # At least one address mandatory
            # remaining_addresses = UserAddress.objects.filter(
            #     user=instance
            # ).order_by('id')

            # if not remaining_addresses.exists():
            #     raise serializers.ValidationError({
            #         'addresses': 'At least one address is required.'
            #     })
            # if requested_primary_address_id is None:
            #     old_primary_address = remaining_addresses.filter(
            #         id=old_primary_address_id
            #     ).first()

            #     if old_primary_address:
            #         requested_primary_address_id = old_primary_address.id
            #     else:
            #         requested_primary_address_id = remaining_addresses.first().id

            # Exactly one primary address
            # remaining_addresses.update(
            #     is_primary=False,
            #     modified_by=current_user
            # )
            # remaining_addresses.filter(
            #     id=requested_primary_address_id
            # ).update(
            #     is_primary=True,
            #     modified_by=current_user
            # )

            # has_changes = True

            #save user audit fileds
            if has_changes:
                instance.modified_by = current_user
                update_fields = set(user_update_fields)
                update_fields.update(['email','phone','password','modified_by','modified_at'])
                instance.save(update_fields=list(update_fields))
            instance._no_changes_detected = not has_changes
            return instance

        password = validated_data.pop('password', None)
        contactinfo_data = validated_data.pop('contactinfo', None)
        addresses_data = validated_data.pop('addresses', None)
        old_email = instance.email
        request = self.context.get('request')
        current_user = request.user if request else None
        has_changes = False
        user_update_fields = []
        for attribute, value in validated_data.items():
            old_value = getattr(instance, attribute)
            if old_value != value:
                setattr(instance, attribute, value)
                user_update_fields.append(attribute)

        if password and not instance.check_password(password):
            instance.set_password(password)
            user_update_fields.append('password')

        if user_update_fields:
            instance.modified_by = current_user
            instance.save(
                update_fields=user_update_fields + ['modified_by','modified_at'])
            has_changes = True
        if contactinfo_data is not None:
            for item in contactinfo_data:
                contactinfo_id = item.get('id')
                # Find existing contact using email or phone
                if not contactinfo_id:
                    if item.get('email'):
                        contactinfo = ContactInfo.objects.filter(
                            user=instance,
                            contact_type='Email',
                            email__iexact=item['email']
                        ).first()

                    elif item.get('phone'):
                        contactinfo = ContactInfo.objects.filter(
                            user=instance,
                            contact_type='Phone',
                            phone=item['phone']
                        ).first()

                    else:
                        contactinfo = None

                    if contactinfo:
                        contactinfo_id = contactinfo.id

                # Existing contact update
                if contactinfo_id:
                    contactinfo = ContactInfo.objects.filter(
                        id=contactinfo_id,
                        user=instance
                    ).first()

                    if not contactinfo:
                        raise serializers.ValidationError({
                            'contactinfo':
                            f'ContactInfo ID {contactinfo_id} not found.'
                        })

                    data = {
                        key: value
                        for key, value in item.items()
                        if key != 'id'
                    }
                    # Check actual changes
                    changed_data = {}
                    for key, value in data.items():
                        old_value = getattr(contactinfo, key)
                        if key == 'email' and old_value and value:
                            if old_value.casefold() == value.casefold():
                                continue

                        elif key == 'phone' and old_value is not None:
                            if str(old_value) == str(value):
                                continue
                        elif old_value == value:
                            continue
                        changed_data[key] = value
                    # Skip unchanged contact
                    if not changed_data:
                        continue
                    serializer = ContactInfoSerializer(
                        instance=contactinfo,
                        data=changed_data,
                        partial=True,
                        context=self.context
                    )

                    serializer.is_valid(raise_exception=True)
                    serializer.save()
                    has_changes = True

                else:
                    # Create new email
                    if item.get('email'):
                        serializer = ContactInfoSerializer(
                            data={
                                'email': item['email'],
                                'is_primary': item.get('is_primary', False)
                            },
                            context={
                                **self.context,
                                'user': instance
                            }
                        )

                        serializer.is_valid(raise_exception=True)
                        serializer.save()
                        has_changes = True

                    # Create new phone
                    if item.get('phone'):
                        serializer = ContactInfoSerializer(
                            data={
                                'phone': item['phone'],
                                'is_primary': item.get('is_primary', False)
                            },
                            context={
                                **self.context,
                                'user': instance
                            }
                        )

                        serializer.is_valid(raise_exception=True)
                        serializer.save()
                        has_changes = True
                    if not item.get('email') and not item.get('phone'):
                        raise serializers.ValidationError({
                            'contactinfo': 'Email or phone is required.'
                        })

            # Ensure primary contact exists
            for contact_type in ['Email', 'Phone']:
                primary_contact = ContactInfo.objects.filter(
                    user=instance,
                    contact_type=contact_type,
                    is_primary=True
                ).first()
                if not primary_contact:
                    primary_contact = ContactInfo.objects.filter(
                        user=instance,
                        contact_type=contact_type
                    ).order_by('id').first()
                    if primary_contact:
                        primary_contact.is_primary = True
                        primary_contact.modified_by = current_user
                        primary_contact.save()
                        has_changes = True
                if primary_contact:
                    ContactInfoSerializer.sync_user_primary(
                        primary_contact
                    )
            # Update login email and default password
            # when primary email changes
            new_primary_email = ContactInfo.objects.filter(
                user=instance,
                contact_type='Email',
                is_primary=True
            ).values_list('email', flat=True).first()
            if new_primary_email and new_primary_email != old_email:
                instance.email = new_primary_email
                new_password = f"{new_primary_email.split('@')[0]}@123"
                instance.set_password(new_password)
                instance.modified_by = current_user
                instance.save(update_fields=['email','password','modified_by','modified_at'])
                has_changes = True

        # update and add address
        if addresses_data is not None:
            demoted_address_ids = []
            for item in addresses_data:
                address_id = item.get('id')
                data = {
                    key: value
                    for key, value in item.items()
                    if key != 'id'
                }
                # Find existing address without ID
                if not address_id:
                    address_fields = ['address','city', 'state','country','zipcode']
                    if all(field in data for field in address_fields):
                        existing_address = UserAddress.objects.filter(
                            user=instance,
                            **{
                                field: data[field]
                                for field in address_fields
                            }
                        ).first()
                        if existing_address:
                            address_id = existing_address.id

                if address_id:
                    # Existing address update
                    address = UserAddress.objects.filter(
                        id=address_id,
                        user=instance
                    ).first()
                    if not address:
                        raise serializers.ValidationError({
                            'addresses':
                            f'Address ID {address_id} not found.'
                        })
                    # Check actual changes
                    serializer = UserAddressSerializer(
                        instance=address,
                        data=data,
                        partial=True,
                        context=self.context
                    )
                    serializer.is_valid(raise_exception=True)
                    update_data = serializer.validated_data
                    changed_data = {
                        field: value
                        for field, value in update_data.items()
                        if getattr(address, field) != value
                    }

                    # Skip unchanged address
                    if not changed_data:
                        continue

                    # Make selected address primary
                    if changed_data.get('is_primary') is True:

                        UserAddress.objects.filter(
                            user=instance,
                            is_primary=True
                        ).exclude(
                            id=address.id
                        ).update(
                            is_primary=False,
                            modified_by=current_user
                        )
                    if (
                        changed_data.get('is_primary') is False
                        and address.is_primary
                    ):

                        demoted_address_ids.append(address.id)

                    for field, value in changed_data.items():
                        setattr(address, field, value)

                    address.modified_by = current_user
                    address.save()
                    has_changes = True

                else:
                    # Create new address
                    serializer = UserAddressSerializer(
                        data=data,
                        context={
                            **self.context,
                            'user': instance
                        }
                    )

                    serializer.is_valid(raise_exception=True)
                    serializer.save(user=instance)

                    has_changes = True

            # Ensure primary address exists
            primary_address = UserAddress.objects.filter(
                user=instance,
                is_primary=True
            ).first()
            if not primary_address:
                next_address = UserAddress.objects.filter(
                    user=instance
                ).exclude(
                    id__in=demoted_address_ids
                ).order_by('id').first()

                if next_address:

                    next_address.is_primary = True
                    next_address.modified_by = current_user

                    next_address.save()

                    has_changes = True
        instance._no_changes_detected = not has_changes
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

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['profile'] = data.pop('profile_details')
        data['contactinfo'] = self.get_contactinfo(instance)
        request = self.context.get('request')
        if request and request.method == 'POST':
            data.pop('modified_by', None)
            data.pop('modified_at', None)

        if instance.modified_by is None:
            data.pop('modified_by', None)
            data.pop('modified_at', None)
        created_by = data.pop('created_by', None)
        created_at = data.pop('created_at', None)
        modified_by = data.pop('modified_by', None)
        modified_at = data.pop('modified_at', None)

        data['created_by'] = created_by
        data['created_at'] = created_at

        if instance.modified_by is not None:
            data['modified_by'] = modified_by
            data['modified_at'] = modified_at

        return data

class ContactInfoSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=False,allow_null=True,allow_blank=True,validators=[])
    phone = serializers.CharField(required=False,allow_null=True,allow_blank=True,max_length=15,validators=[],trim_whitespace=True) 
    class Meta:
        model = ContactInfo
        fields = ['id', 'email', 'phone', 'is_primary']
        read_only_fields = ['id']

    def validate(self, attrs):
        email = attrs.get(
            'email',
            getattr(self.instance, 'email', None)
        )
        phone = attrs.get(
            'phone',
            getattr(self.instance, 'phone', None)
        )

        if not email and not phone:
            raise serializers.ValidationError({
                'contactinfo': 'Email or phone is required.'
            })

        # Email duplicate validation
        if email:
            if not self.instance or email.casefold() != (self.instance.email or '').casefold():

                duplicate = ContactInfo.objects.filter(
                    email__iexact=email
                )

                if self.instance:
                    duplicate = duplicate.exclude(id=self.instance.id)

                if duplicate.exists():
                    raise serializers.ValidationError({
                        'email': [
                            f"The email '{email}' is already registered."
                        ]
                    })

                duplicate_user = User.objects.filter(
                    email__iexact=email
                )

                if self.instance and self.instance.user:
                    duplicate_user = duplicate_user.exclude(
                        id=self.instance.user_id
                    )

                if duplicate_user.exists():
                    raise serializers.ValidationError({
                        'email': [
                            f"The email '{email}' is already registered."
                        ]
                    })

        # Phone duplicate validation
        if phone:
            if not self.instance or str(phone) != str(self.instance.phone or ''):

                duplicate = ContactInfo.objects.filter(
                    phone=phone
                )

                if self.instance:
                    duplicate = duplicate.exclude(id=self.instance.id)

                if duplicate.exists():
                    raise serializers.ValidationError({
                        'phone': [
                            f"The phone number '{phone}' is already registered."
                        ]
                    })

                duplicate_user = User.objects.filter(
                    phone=phone
                )

                if self.instance and self.instance.user:
                    duplicate_user = duplicate_user.exclude(
                        id=self.instance.user_id
                    )

                if duplicate_user.exists():
                    raise serializers.ValidationError({
                        'phone': [
                            f"The phone number '{phone}' is already registered."
                        ]
                    })

        # Existing single primary validation
        if (
            self.instance
            and 'is_primary' in attrs
            and attrs['is_primary'] is False
            and self.instance.is_primary
        ):
            total_contacts = ContactInfo.objects.filter(
                user=self.instance.user,
                contact_type=self.instance.contact_type
            ).count()

            if total_contacts == 1:
                if self.instance.contact_type == 'Email':
                    raise serializers.ValidationError({
                        'contactinfo': 'At least one email must remain primary.'
                    })

                elif self.instance.contact_type == 'Phone':
                    raise serializers.ValidationError({
                        'contactinfo': 'At least one phone number must remain primary.'
                    })

        # Email present hai toh Email type rahega.
        # Otherwise Phone type rahega.
        attrs['contact_type'] = 'Email' if email else 'Phone'

        return attrs

#     def validate(self, attrs):
#         email = attrs.get(
#             'email',
#             getattr(self.instance, 'email', None)
#         )
#         phone = attrs.get(
#             'phone',
#             getattr(self.instance, 'phone', None)
#         )

#         if email and phone:
#             raise serializers.ValidationError({
#                 'contactinfo': 'Email and phone must be separate records.'
#             })

#         if not email and not phone:
#             raise serializers.ValidationError({
#                 'contactinfo': 'Email or phone is required.'
#             })

#         if email:
#             contact_type = 'Email'
#             # Unchanged existing email ko dobara validate nahi karna
#             if not self.instance or email != self.instance.email:
#                 duplicate = ContactInfo.objects.filter(
#                     email__iexact=email
#                 )

#                 if self.instance:
#                     duplicate = duplicate.exclude(
#                         id=self.instance.id
#                     )

#                 if duplicate.exists():
#                     raise serializers.ValidationError({
#                         'email': [ f"The email '{email}' is already registered."]
#                     })

#                 duplicate_user = User.objects.filter(
#                     email__iexact=email
#                 )

#                 if self.instance and self.instance.user:
#                     duplicate_user = duplicate_user.exclude(
#                         id=self.instance.user_id
#                     )

#                 if duplicate_user.exists():
#                     raise serializers.ValidationError({
#                         'email':  [
#                             f"The email '{email}' is already registered."
#                         ]
#                                    })
#         else:
#             contact_type = 'Phone'

#             # Unchanged existing phone ko dobara validate nahi karna
#             if not self.instance or phone != self.instance.phone:

#                 duplicate = ContactInfo.objects.filter(
#                     phone=phone
#                 )

#                 if self.instance:
#                     duplicate = duplicate.exclude(
#                         id=self.instance.id
#                     )

#                 if duplicate.exists():
#                     raise serializers.ValidationError({
#                         'phone':[
#                         f"The phone number '{phone}' is already registered."
#                     ]
#                    })                 

#                 duplicate_user = User.objects.filter(
#                     phone=phone
#                 )

#                 if self.instance and self.instance.user:
#                     duplicate_user = duplicate_user.exclude(
#                         id=self.instance.user_id
#                     )

#                 if duplicate_user.exists():
#                     raise serializers.ValidationError({
#                         'phone': [
#         f"The phone number '{phone}' is already registered."
#     ]
# })

#         # Single email/phone ko primary False nahi kar sakte
#         if (
#             self.instance
#             and 'is_primary' in attrs
#             and attrs['is_primary'] is False
#             and self.instance.is_primary
#         ):
#             total_contacts = ContactInfo.objects.filter(
#                 user=self.instance.user,
#                 contact_type=self.instance.contact_type
#             ).count()

#             if total_contacts == 1:
#                 if self.instance.contact_type == 'Email':
#                     raise serializers.ValidationError({
#                         'contactinfo': 'At least one email must remain primary.'
#                     })

#                 elif self.instance.contact_type == 'Phone':
#                     raise serializers.ValidationError({
#                         'contactinfo': 'At least one phone number must remain primary.'
#                     })
#         attrs['contact_type'] = contact_type
#         return attrs

    @transaction.atomic
    def create(self, validated_data):
        user = self.context.get('user')
        if user is None:
            raise serializers.ValidationError('User is required.')

        contact_type = validated_data.pop('contact_type')
        is_primary = validated_data.pop('is_primary', False)

        existing_primary = ContactInfo.objects.filter(
            user=user,
            contact_type=contact_type,
            is_primary=True
        ).exists()

        # Agar is type ka pehla record hai, then automatically primary bana do.
        # if not existing_primary:
        #     is_primary = True

        if contact_type == 'Phone':
            is_primary = validated_data.pop('is_primary', False)
        else:
            if not existing_primary:
                is_primary = True

        if is_primary:
            ContactInfo.objects.filter(
                user=user,
                contact_type=contact_type,
                is_primary=True
            ).update(is_primary=False)

        # Naya record primary hai toh purana primary hata do.
        if is_primary:
            ContactInfo.objects.filter(
                user=user,
                contact_type=contact_type,
                is_primary=True
            ).update(is_primary=False)

        request = self.context.get('request')
        current_user = request.user if request else user
        validated_data.pop('is_primary', None)

        contact = ContactInfo.objects.create(
            user=user,
            contact_type=contact_type,
            is_primary=is_primary,
            **validated_data
        )
        if contact.is_primary:
            self.sync_user_primary(contact)

        return contact

    
    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context.get('request')
        current_user = request.user if request else None
        contact_type = instance.contact_type
        # Check whether is_primary was explicitly passed
        is_primary_provided = 'is_primary' in validated_data
        requested_is_primary = validated_data.get(
            'is_primary',
            instance.is_primary
        )
        # Already primary contact ko dobara primary banane par error
        if (
            is_primary_provided
            and instance.is_primary
            and requested_is_primary is True
        ):
            raise serializers.ValidationError({
                'is_primary': 'This contact is already primary.'
            })

        # Existing email update permission
        if (
            contact_type == 'Email'
            and 'email' in validated_data
            and validated_data['email'] != instance.email
        ):

            profile_name = (
                current_user.profile.name.strip().casefold().replace(" ", "")
                if current_user and current_user.profile
                else ""
            )

            if profile_name not in ['admin', 'superadmin']:
                raise serializers.ValidationError({
                    'email': 'You are not allowed to update email.'
                })

        validated_data.pop('contact_type', None)
        # Non-primary contact ko primary banana
        if requested_is_primary is True:

            ContactInfo.objects.filter(
                user=instance.user,
                contact_type=contact_type,
                is_primary=True
            ).exclude(
                id=instance.id
            ).update(
                is_primary=False,
                modified_by=current_user
            )

        # Update selected contact fields
        for field, value in validated_data.items():
            setattr(instance, field, value)

        instance.is_primary = requested_is_primary
        instance.modified_by = current_user
        instance.save()

        # CASE 6:
        # Existing primary ko non-primary banane par
        # next available contact ko primary banana
        if (
            is_primary_provided
            and requested_is_primary is False
            and instance.is_primary is False
        ):

            another_primary = ContactInfo.objects.filter(
                user=instance.user,
                contact_type=contact_type,
                is_primary=True
            ).exists()

            if not another_primary:

                next_contact = ContactInfo.objects.filter(
                    user=instance.user,
                    contact_type=contact_type
                ).exclude(
                    id=instance.id
                ).first()

                if next_contact:
                    next_contact.is_primary = True
                    next_contact.modified_by = current_user
                    next_contact.save(update_fields=[
                        'is_primary',
                        'modified_by'
                    ])

        # Sync selected primary contact with User model
        primary_contact = ContactInfo.objects.filter(
            user=instance.user,
            contact_type=contact_type,
            is_primary=True
        ).first()

        if primary_contact:
            self.sync_user_primary(primary_contact)

        return instance

    @staticmethod
    def sync_user_primary(contactinfo):
        if contactinfo is None or contactinfo.user is None:
            return

        user = contactinfo.user
        update_fields = []
        if contactinfo.email:
            user.email = contactinfo.email
            update_fields.append('email')

        if contactinfo.phone:
            user.phone = contactinfo.phone
            update_fields.append('phone')

        if update_fields:
            user.save(update_fields=update_fields)
    
    # @staticmethod
    # def sync_user_primary(contactinfo):
    #     if contactinfo is None or contactinfo.user is None:
    #         return
    #     user = contactinfo.user
    #     if contactinfo.contact_type == 'Email':
    #         user.email = contactinfo.email
    #     elif contactinfo.contact_type == 'Phone':
    #         user.phone = contactinfo.phone
    #     user.save(update_fields=['email', 'phone'])


class UserAddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserAddress
        fields = ['id','address','city','state','country', 'zipcode','is_primary' ]
        read_only_fields = ['id']

    @transaction.atomic
    def create(self, validated_data):
        user = validated_data.pop(
            'user',
            self.context.get('user')
        )

        if user is None:
            raise serializers.ValidationError(
                'User is required.'
            )

        existing_primary = UserAddress.objects.filter(
            user=user,
            is_primary=True
        ).exists()

        is_primary = validated_data.get('is_primary', False)
        if not existing_primary:
            is_primary = True

        if is_primary:
            UserAddress.objects.filter(
                user=user,
                is_primary=True
            ).update(is_primary=False)

        request = self.context.get('request')
        current_user = request.user if request else user
        validated_data.pop('is_primary', None)
        return UserAddress.objects.create(
            user=user,
            is_primary=is_primary,
            created_by=current_user,
            **validated_data
        )

    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context.get('request')
        current_user = request.user if request else None

        is_primary = validated_data.get(
            'is_primary',
            instance.is_primary
        )
        if instance.is_primary and is_primary is False:
            other_addresses = UserAddress.objects.filter(
                user=instance.user
            ).exclude(id=instance.id)

            if not other_addresses.exists():
                raise serializers.ValidationError({
                    'is_primary': 'At least one primary address is required.'
                })

        for field, value in validated_data.items():
            setattr(instance, field, value)

        if is_primary:
            UserAddress.objects.filter(
                user=instance.user,
                is_primary=True
            ).exclude(id=instance.id).update(
                is_primary=False
            )
        instance.is_primary = is_primary
        instance.modified_by = current_user
        instance.save()

        if not instance.is_primary:
            another_primary = UserAddress.objects.filter(
                user=instance.user,
                is_primary=True
            ).exists()

            if not another_primary:
                first_address = UserAddress.objects.filter(
                    user=instance.user
                ).exclude(
                    id=instance.id
                ).order_by('id').first()

                # first_address = UserAddress.objects.filter(
                #     user=instance.user
                # ).order_by('id').first()

                if first_address:
                    first_address.is_primary = True
                    first_address.modified_by = current_user
                    first_address.save(update_fields=[
                        'is_primary',
                        'modified_by'
                    ])

        return instance


class ProfileSerializer(serializers.ModelSerializer):
    name = serializers.CharField(required=False)
    permissions = serializers.ListField(child=StrictIntegerField(),
        required=False,write_only=True)
    permissions_configured = serializers.BooleanField(read_only=True)
    class Meta:
        model = Profile
        fields = ['id','name','is_default','permissions','permissions_configured']
        read_only_fields = ['id','is_default','permissions_configured']
            
        
    def validate_name(self, value):
        raw_name = self.initial_data.get('name')
        if not isinstance(raw_name, str):
            raise serializers.ValidationError("Profile name must be a string.")
        value = value.strip()
        if not value:
            raise serializers.ValidationError(
                "Profile name cannot be empty."
            )
        if not value.replace(" ", "").isalpha():
            raise serializers.ValidationError(
                "Profile name must contain only alphabets."
            )
        queryset = Profile.objects.filter(
            name__iexact=value
        )
        if self.instance:
            queryset = queryset.exclude(
                pk=self.instance.pk
            )

        if queryset.exists():
            raise serializers.ValidationError(
                "A profile with this name already exists."
            )
        return value

    def validate_permissions(self, value):
        # Permissions can only be assigned while updating a Profile.
        if not self.instance:
            raise serializers.ValidationError(
                "Permissions cannot be assigned while creating a Profile."
            )
        # Check duplicate IDs and validate actual Permission records.
        try:
            permissions = validate_permission_ids(value)
        except ValueError as error:
            raise serializers.ValidationError(str(error))

        request = self.context.get('request')

        if not request:
            raise serializers.ValidationError(
                "Request context is required."
            )

        user = request.user
        user_profile = getattr(user, 'profile', None)
        if not user_profile:
            raise serializers.ValidationError(
                "You do not have permission to assign permissions."
            )
        logged_in_profile = (
            user_profile.name.strip().casefold().replace(" ", "")
        )
        target_profile_name = (
            self.instance.name.strip().casefold().replace(" ", "")
        )
        # Super Admin can assign permissions to any Profile.
        if logged_in_profile == 'superadmin':
            return permissions
        # Only Admin and Super Admin can assign permissions.
        if logged_in_profile != 'admin':
            raise serializers.ValidationError(
                "You do not have permission to assign permissions."
            )
        # Admin cannot modify Admin or Super Admin Profile permissions.
        if target_profile_name in ['admin', 'superadmin']:
            raise serializers.ValidationError(
                "Admin cannot assign permissions to Admin or Super Admin Profile."
            )
        # Admin can assign only permissions available in own Profile.
        admin_permission_ids = set(
            user_profile.permissions.values_list(
                'id',
                flat=True
            )
        )
        restricted_ids = [
            permission.id
            for permission in permissions
            if permission.id not in admin_permission_ids
        ]
        if restricted_ids:
            raise serializers.ValidationError({
                "restricted_ids": restricted_ids,
                "message": (
                    "Admin can assign only permissions "
                    "available in their own Profile."
                )
            })

        return permissions

    def validate(self, attrs):
        request = self.context.get('request')
        # PROFILE CREATE
        if self.instance is None:
            if 'permissions' in self.initial_data:
                raise serializers.ValidationError({
                    'permissions': (
                        'Permissions cannot be assigned while creating a Profile.'
                    )
                })
            if 'name' not in attrs:
                raise serializers.ValidationError({
                    'name': 'Profile name is required.'
                })
            return attrs

        # PROFILE UPDATE
        if request:
            allowed_fields = {'permissions'}
            unexpected_fields = [
                field
                for field in self.initial_data.keys()
                if field not in allowed_fields
            ]
            if unexpected_fields:
                raise serializers.ValidationError({
                    field: (
                        'Only permissions can be updated through '
                        'this API.'
                    )
                    for field in unexpected_fields
                })
            # PUT requires permissions.
            if (
                request.method == 'PUT'
                and 'permissions' not in self.initial_data
            ):
                raise serializers.ValidationError({
                    'permissions': (
                        'Permissions field is required for PUT.'
                    )
                })
        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        permissions = validated_data.pop(
            'permissions',
            None
        )

        # PATCH without permissions: no changes.
        if permissions is None:
            return instance
        # Replace existing permissions with submitted permissions.
        instance.permissions.set(permissions)
        instance.permissions_configured = True
        instance.save(
            update_fields=['permissions_configured']
        )
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # Return actual Permission IDs in GET response.
        data['permissions'] = list(
            instance.permissions.order_by('id').values_list(
                'id',
                flat=True
            )
        )
        return data


# class ProfileSerializer(serializers.ModelSerializer):
#     name = serializers.CharField(required=False)

#     permissions = serializers.PrimaryKeyRelatedField(
#         many=True,
#         queryset=Permission.objects.select_related(
#             "content_type"
#         ).all(),
#         required=False
#     )

#     class Meta:
#         model = Profile
#         fields = [
#             "id",
#             "name",
#             "is_default",
#             "permissions",
#             "permissions_configured",
#         ]
#         read_only_fields = [
#             "id",
#             "is_default",
#             "permissions_configured",
#         ]

#     def validate_name(self, value):
#         if not isinstance(value, str):
#             raise serializers.ValidationError(
#                 "Profile name must be a string."
#             )

#         value = value.strip()

#         if not value:
#             raise serializers.ValidationError(
#                 "Profile name cannot be empty."
#             )

#         if not value.replace(" ", "").isalpha():
#             raise serializers.ValidationError(
#                 "Profile name must contain only alphabets."
#             )

#         queryset = Profile.objects.filter(name__iexact=value)

#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)

#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A profile with this name already exists."
#             )

#         return value

#     def validate_permissions(self, value):

#         # Profile create ke time permissions allowed nahi hain.
#         if self.instance is None:
#             raise serializers.ValidationError(
#                 "Permissions can only be assigned when creating "
#                 "the first user or updating an existing profile."
#             )

#         permission_ids = [
#             permission.id for permission in value
#         ]

#         if len(permission_ids) != len(set(permission_ids)):
#             raise serializers.ValidationError(
#                 "Duplicate permission IDs are not allowed."
#             )

#         request = self.context.get("request")

#         if not request:
#             raise serializers.ValidationError(
#                 "Request context is required."
#             )

#         user = request.user
#         user_profile = getattr(user, "profile", None)

#         if not user_profile:
#             raise serializers.ValidationError(
#                 "You do not have permission to assign permissions."
#             )

#         profile_name = (
#             user_profile.name.strip()
#             .casefold()
#             .replace(" ", "")
#         )

#         # Super Admin can assign all existing permissions.
#         if profile_name == "superadmin":
#             return value

#         # Admin can assign only permissions available in its profile.
#         if profile_name == "admin":

#             allowed_permission_ids = set(
#                 user_profile.permissions.values_list(
#                     "id",
#                     flat=True
#                 )
#             )

#             restricted_permissions = [
#                 permission_id
#                 for permission_id in permission_ids
#                 if permission_id not in allowed_permission_ids
#             ]

#             if restricted_permissions:
#                 raise serializers.ValidationError({
#                     "restricted_permissions": restricted_permissions,
#                     "message": (
#                         "You can assign only permissions available "
#                         "in your own profile."
#                     )
#                 })

#             return value

#         raise serializers.ValidationError(
#             "You do not have permission to assign permissions."
#         )

#     def validate(self, attrs):

#         if self.instance is None:

#             # New Profile requires name.
#             if "name" not in attrs:
#                 raise serializers.ValidationError({
#                     "name": "Profile name is required."
#                 })

#             # New Profile cannot receive permissions.
#             if "permissions" in attrs:
#                 raise serializers.ValidationError({
#                     "permissions": (
#                         "Permissions cannot be assigned while "
#                         "creating a profile."
#                     )
#                 })

#         else:

#             # Existing Profile name cannot be changed through this API.
#             if "name" in attrs:
#                 raise serializers.ValidationError({
#                     "name": "Profile name cannot be updated."
#                 })

#             # PUT requires permission IDs.
#             if not self.partial and "permissions" not in attrs:
#                 raise serializers.ValidationError({
#                     "permissions": "This field is required."
#                 })

#         return attrs

#     @transaction.atomic
#     def update(self, instance, validated_data):

#         permissions_provided = "permissions" in validated_data

#         permissions = validated_data.pop("permissions", [])

#         instance = super().update(instance, validated_data)

#         if permissions_provided:

#             instance.permissions.set(permissions)

#             instance.permissions_configured = True

#             instance.save(
#                 update_fields=["permissions_configured"]
#             )

#         return instance



# class ProfileSerializer(serializers.ModelSerializer):
#     permissions = serializers.ListField(
#         child=serializers.CharField(),
#         required=False
#     )
#     class Meta:
#         model = Profile
#         fields = ['id', 'name', 'is_default', 'permissions']
#         read_only_fields = ['is_default']
#     def validate_name(self, value):
#         raw_name = self.initial_data.get('name')
#         if not isinstance(raw_name, str):
#             raise serializers.ValidationError(
#                 "Profile name must be a string."
#             )
#         value = value.strip()
#         if not value:
#             raise serializers.ValidationError(
#                 "Profile name cannot be empty."
#             )
#         if not value.replace(" ", "").isalpha():
#             raise serializers.ValidationError(
#                 "Profile name must contain only alphabets."
#             )
#         queryset = Profile.objects.filter(name__iexact=value)
#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)
#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A profile with this name already exists."
#             )
#         return value

#     def validate_permissions(self, value):
#         # Check duplicate permissions
#         if len(value) != len(set(value)):
#             raise serializers.ValidationError(
#                 "Duplicate permissions are not allowed."
#             )
#         # Check whether permissions exist
#         invalid_permissions = [
#             permission
#             for permission in value
#             if permission not in AVAILABLE_PERMISSIONS
#         ]
#         if invalid_permissions:
#             raise serializers.ValidationError({
#                 "invalid_permissions": invalid_permissions,
#                 "message": "Invalid permission codes."
#             })
#         request = self.context.get('request')
#         if not request:
#             raise serializers.ValidationError(
#                 "Request context is required."
#             )
#         user = request.user
#         profile = getattr(user, 'profile', None)
#         if not profile:
#             raise serializers.ValidationError(
#                 "You do not have permission to assign permissions."
#             )
#         profile_name = (
#             profile.name.strip().casefold().replace(" ", "")
#         )
#         # Super Admin can assign all available permissions
#         if profile_name == "superadmin":
#             return value
#         # Admin can assign only permissions available to itself
#         if profile_name == "admin":
#             allowed_permissions = profile.permissions or []
#             restricted_permissions = [
#                 permission
#                 for permission in value
#                 if permission not in allowed_permissions
#             ]
#             if restricted_permissions:
#                 raise serializers.ValidationError({
#                     "restricted_permissions": restricted_permissions,
#                     "message": (
#                         "You can assign only permissions "
#                         "available in your own profile."
#                     )
#                 })
#             return value
#         raise serializers.ValidationError(
#             "You do not have permission to assign permissions."
#         )

# class ProfileSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = Profile
#         fields = ['id', 'name', 'is_default']
#         read_only_fields = ['is_default']

#     def validate_name(self, value):
#         raw_name = self.initial_data.get('name')
#         if not isinstance(raw_name, str):
#             raise serializers.ValidationError(
#                 "Profile name must be a string."
#             )

#         value = value.strip()
#         if not value:
#             raise serializers.ValidationError(
#                 "Profile name cannot be empty."
#             )
#         if not value.replace(" ", "").isalpha():
#             raise serializers.ValidationError(
#                 "Profile name must contain only alphabets."
#             )
#         queryset = Profile.objects.filter(name__iexact=value)
#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)
#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A profile with this name already exists."
#             )

#         return value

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

    # def create(self, validated_data):
    #     validated_data['is_default'] = False
    #     return super().create(validated_data)


class StatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = Status
        fields = ['id', 'name', 'is_default']
        read_only_fields = ['id', 'is_default']

    def validate_name(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Status name cannot be empty."
            )

        value = value.title()

        queryset = Status.objects.filter(name__iexact=value)

        if self.instance:
            queryset = queryset.exclude(pk=self.instance.pk)

        if queryset.exists():
            raise serializers.ValidationError(
                "A status with this name already exists."
            )

        return value



# class StatusSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = Status
#         fields = ['id', 'name', 'is_default']
#         read_only_fields = ['id', 'is_default']

#     def validate_name(self, value):
#         value = value.strip()

#         if not value:
#             raise serializers.ValidationError(
#                 "Status name cannot be empty."
#             )

#         value = value.title()

#         queryset = Status.objects.filter(name__iexact=value)

#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)

#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A status with this name already exists."
#             )

#         return value

#     def create(self, validated_data):
#         validated_data['is_default'] = False
#         return super().create(validated_data)

    # def create(self, validated_data):
    #     name = validated_data['name']
    #     validated_data['is_default'] = (
    #         name.casefold() in
    #         [profile.casefold() for profile in self.SYSTEM_PROFILES]
    #     )
    #     return Profile.objects.create(**validated_data)

# class ProjectStatusSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = ProjectStatus
#         fields = ['id', 'name', 'is_default']
#         read_only_fields = ['id', 'is_default']
#     def validate_name(self, value):
#         value = value.strip()
#         if not value:
#             raise serializers.ValidationError(
#                 "Project status name cannot be empty."
#             )

#         # Standardize name
#         value = value.title().replace('Ai', 'AI')
#         queryset = ProjectStatus.objects.filter(name__iexact=value)
#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)
#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A project status with this name already exists."
    #         )
    #     return value

    # def create(self, validated_data):
    #     validated_data['is_default'] = False
    #     return super().create(validated_data)

# class ProjectTypeSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = ProjectType
#         fields = ['id', 'name', 'is_default']
#         read_only_fields = ['id', 'is_default']
#     def validate_name(self, value):
#         value = value.strip()
#         if not value:
#             raise serializers.ValidationError(
#                 "Project type name cannot be empty."
#             )

#         # Standardize name
#         value = value.title().replace('Ai', 'AI')
#         queryset = ProjectType.objects.filter(name__iexact=value)
#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)
#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A project type with this name already exists."
#             )
#         return value

#     def create(self, validated_data):
#         validated_data['is_default'] = False
#         return ProjectType.objects.create(**validated_data)

# class ProjectStatusSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = ProjectStatus
#         fields = ['id', 'name', 'is_default']
#         read_only_fields = ['id', 'is_default']

#     def validate_name(self, value):
#         value = value.strip()
#         if not value:
#             raise serializers.ValidationError(
#                 "Project status name cannot be empty."
#             )
#         # Standardize name
#         value = value.title().replace('Ai', 'AI')
#         queryset = ProjectStatus.objects.filter(name__iexact=value)
#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)
#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A project status with this name already exists."
#             )
#         return value

#     def create(self, validated_data):
#         validated_data['is_default'] = False
#         return ProjectStatus.objects.create(**validated_data)

# class TaskStatusSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = TaskStatus
#         fields = ['id', 'name', 'is_default']
#         read_only_fields = ['id', 'is_default']

#     def validate_name(self, value):
#         value = value.strip()
#         if not value:
#             raise serializers.ValidationError(
#                 "Task status name cannot be empty."
#             )
#         value = value.title()
#         queryset = TaskStatus.objects.filter(name__iexact=value)
#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)
#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A task status with this name already exists."
#             )
#         return value

#     def create(self, validated_data):
#         validated_data['is_default'] = False
#         return TaskStatus.objects.create(**validated_data)

# class TaskStatusSerializer(serializers.ModelSerializer):
#     class Meta:
#         model = TaskStatus
#         fields = ['id', 'name', 'is_default']
#         read_only_fields = ['id', 'is_default']

#     def validate_name(self, value):
#         value = value.strip()
#         if not value:
#             raise serializers.ValidationError(
#                 "Task status name cannot be empty."
#             )
#         value = value.title()
#         queryset = TaskStatus.objects.filter(name__iexact=value)
#         if self.instance:
#             queryset = queryset.exclude(pk=self.instance.pk)
#         if queryset.exists():
#             raise serializers.ValidationError(
#                 "A task status with this name already exists."
#             )

#         return value

#     def create(self, validated_data):
#         validated_data['is_default'] = False
#         return super().create(validated_data)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        required = True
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
    manager = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(),
    required=True,allow_null=False,error_messages={'incorrect_type': 'Manager must be an integer ID.', 'does_not_exist': 'Manager with ID "{pk_value}" does not exist. Please enter a valid manager ID.'})
    project_type = serializers.JSONField(required=False,allow_null=True,write_only=True)
    project_status = serializers.JSONField(required=False,allow_null=True,write_only=True)  


    # project_type = serializers.PrimaryKeyRelatedField(queryset=ProjectType.objects.all(),
    # required=False,allow_null=True,pk_field=StrictIntegerField(),
    # error_messages={
    #     'incorrect_type': 'Project Type must be an integer ID.',
    #     'does_not_exist': 'Project Type with ID "{pk_value}" does not exist. Please enter a valid project type ID.'})
    # project_status = serializers.PrimaryKeyRelatedField(queryset=ProjectStatus.objects.all(),
    # required=False,allow_null=True,pk_field=StrictIntegerField(),
    # error_messages={
    #     'incorrect_type': 'Project Status must be an integer ID.',
    #     'does_not_exist': 'Project Status with ID "{pk_value}" does not exist. Please enter a valid project status ID.'
    # })
    attachments = serializers.ListField(child=serializers.FileField(),
    required=False,write_only=True)
    created_by = serializers.SerializerMethodField()
    modified_by = serializers.SerializerMethodField()
    # new_attachments = serializers.ListField( # list field  use so that multiple file  can be uploaded
    #     child=serializers.FileField(), 
    #     required=False,
    #     write_only=True
    # )
    delete_attachment_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        write_only=True
    )
    class Meta:
        model = Project
        fields = ['id','project_title','project_type','description','attachments','project_status',
                  'client','client_user','manager','start_date','date_of_completion','created_at','created_by','modified_at','modified_by',
                  'delete_attachment_ids', ] 
       
        read_only_fields = ['id','created_at','created_by','modified_at','modified_by']

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data['attachments'] = self.get_attachments(instance)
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

        ordered_data = {}            
        type_status_added = False
        for key, value in data.items():

            if key in ['created_at', 'created_by'] and not type_status_added:
                ordered_data['project_type'] = data['project_type']
                ordered_data['project_status'] = data['project_status']
                type_status_added = True

            if key == 'manager':
                ordered_data['manager'] = manager_data
            else:
                ordered_data[key] = value

        if not type_status_added:
            ordered_data['project_type'] = data['project_type']
            ordered_data['project_status'] = data['project_status']

        return ordered_data

        # ordered_data = {}
        # for key, value in data.items():
        #     if key == 'manager':
        #         ordered_data['manager'] = manager_data
        #     else:
        #         ordered_data[key] = value

        # return ordered_data
    
    def validate_project_title(self, value):
        if value and value.strip():
            projects= Project.objects.filter(project_title__iexact=value.strip())
            if self.instance:
                projects= projects.exclude(pk= self.instance.pk)
            if projects.exists():
                raise serializers.ValidationError("A project with this title already exists.")
        return value

    def validate_project_type(self, value):
        if value is None:
            return None
        return validate_name_or_integer_id(
            value, ProjectType, "Project Type"
        )

    def validate_project_status(self, value):
        if value is None:
            return None
        return validate_name_or_integer_id(
            value, Status, "Project Status"
        )
    # def validate_project_status(self, value):
    #     if value is None:
    #         return None
    #     return validate_name_or_integer_id(
    #         value, ProjectStatus, "Project Status"
    #     )
    
    def validate(self, attrs):
    # Manager field-level permission
        request = self.context.get('request')
        # Manager ID validation
        if request and 'manager' in self.initial_data:
            manager_input = self.initial_data.get('manager')
            content_type = request.content_type.split(';')[0].strip().lower()
            if content_type == 'application/json':
                if type(manager_input) is not int:
                    raise serializers.ValidationError({
                        'manager': 'A valid integer is required.'
                    })

            elif content_type == 'multipart/form-data':
                if not (
                    isinstance(manager_input, str)
                    and manager_input.isdigit()
                ):
                    raise serializers.ValidationError({
                        'manager': 'A valid integer is required.'
                    })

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
                    'attachments',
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
        manager = attrs.get('manager')
        if manager is not None:
            if manager.status != 'Active':
                raise serializers.ValidationError({
                    'error': f'Manager with ID {manager} is not active.'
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
        attachments = validated_data.pop('attachments', [])
        validated_data.pop('delete_attachment_ids', [])

        request = self.context.get('request')
        user = request.user if request else None

        project = Project.objects.create(
            created_by=user,
            modified_by=user,
            **validated_data #** dictionary unpacking
        )

        for file in attachments:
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
        attachments = validated_data.pop('attachments', [])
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
        for file in attachments:
            ProjectAttachment.objects.create(
                project=instance,
                file=file,
                file_name=file.name
            )

        return instance
class ProjectAttachmentSerializer(serializers.ModelSerializer):
    # uploaded_by = serializers.SerializerMethodField()
    # modified_by = serializers.SerializerMethodField()
    class Meta:
        model = ProjectAttachment
        fields = ['id', 'file', 'file_name']

        read_only_fields = ['id']

class ProjectMappingSerializer(serializers.ModelSerializer):
    project = serializers.IntegerField(required=True)
    team_leaders = serializers.ListField(child=serializers.IntegerField(),
    required=False,allow_empty=False,error_messages={
        'empty': 'Team Leader is required.',
        'required': 'Team Leader is required.'
    })
    developers = serializers.ListField(child=serializers.IntegerField(),
    required=False,allow_empty=True)
    created_by = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)
    assign_by = serializers.JSONField(read_only=True)
    class Meta:
        model = ProjectMapping
        fields = ['id','project','team_leaders','developers', 'assign_by','created_by','created_at']
     
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        profile = (
            getattr(request.user, "profile", None)
            if request else None
        )

        if profile:
            profile_name = (
                profile.name.strip().casefold().replace(" ", "")
            )

            # TeamLeader does not need to send team_leaders
            if profile_name == "teamleader":
                self.fields["team_leaders"].required = False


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

        request = self.context.get("request")

        if not request:
            raise serializers.ValidationError(
                "Request context is required."
            )

        user = request.user

        profile_name = (
            user.profile.name.strip().casefold().replace(" ", "")
            if user.profile else ""
        )

        # TeamLeader can access only already assigned projects
        if profile_name == "teamleader":

            mapping_exists = ProjectMapping.objects.filter(
                project=project,
                project__is_deleted=False,
                team_leaders=user
            ).exists()

            if not mapping_exists:
                raise serializers.ValidationError(
                    "You are not assigned to this project."
                )

        # Only Admin, Super Admin and Manager are allowed otherwise
        elif profile_name not in ["admin", "superadmin", "manager"]:
            raise serializers.ValidationError(
                "You do not have permission for this project."
            )

        # Manager can access only their assigned projects
        if profile_name == "manager" and project.manager_id != user.id:
            raise serializers.ValidationError(
                "You are not assigned to this project."
            )

        return project.id

    def validate_team_leaders(self, value):
        team_leader_objects = []
        project_id = self.initial_data.get(
            "project",
            getattr(self.instance, "project_id", None)
        )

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

            existing_mappings = ProjectMapping.objects.filter(
                project_id=project_id,
                team_leaders=user
            )

            if self.instance:
                existing_mappings = existing_mappings.exclude(
                    id=self.instance.id
                )

            if existing_mappings.exists():
                raise serializers.ValidationError(
                    f"Team Leader with ID {user_id} is already assigned to this project."
                )

            team_leader_objects.append(user)

        return team_leader_objects

    def validate_developers(self, value):
        developer_objects = []
        project_id = self.initial_data.get(
            "project",
            getattr(self.instance, "project_id", None)
        )

        for user_id in value:
            try:
                user = User.objects.get(
                    id=user_id,
                    status='Active'
                )
            except User.DoesNotExist:
                raise serializers.ValidationError(
                    f"Developer with ID {user_id} does not exist or is inactive."
                )

            profile_name = (
                user.profile.name.strip().casefold().replace(" ", "")
                if user.profile else ""
            )

            if profile_name != "developer":
                raise serializers.ValidationError(
                    f"User with ID {user_id} is not a Developer."
                )

            existing_mappings = ProjectMapping.objects.filter(
                project_id=project_id,
                developers=user
            )

            if self.instance:
                existing_mappings = existing_mappings.exclude(
                    id=self.instance.id
                )

            if existing_mappings.exists():
                raise serializers.ValidationError(
                    f"Developer with ID {user_id} is already assigned to this project."
                )

            developer_objects.append(user)

        return developer_objects
    def validate(self, attrs):
        request = self.context.get("request")
        user = request.user
        profile_name = (
            user.profile.name.strip().casefold().replace(" ", "")
            if user.profile else ""
        )
        team_leaders = attrs.get("team_leaders", [])
        developers = attrs.get("developers", [])

        # TeamLeader can assign only Developers
        if profile_name == "teamleader":
            if not developers:
                raise serializers.ValidationError({
                    "developers": "At least one Developer must be assigned."
                })

        # Admin, Super Admin and Manager
        else:
            if not team_leaders and not developers:
                raise serializers.ValidationError(
                    "At least one Team Leader or Developer must be assigned."
                )

        return attrs

    def get_created_by(self, obj):
        if obj.created_by is None:
            return None

        user = obj.created_by

        return {
            'id': user.id,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'email': user.email,
            'profile': {
                'id': user.profile.id,
                'name': user.profile.name,
                'is_default': user.profile.is_default
            } if user.profile else None
        }

    def to_representation(self, instance):
        project = instance.project
        def get_user_data(user):
            if not user:
                return None
            return {
                'id': user.id,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'email': user.email,
                'profile': {
                    'id': user.profile.id,
                    'name': user.profile.name,
                    'is_default': user.profile.is_default
                } if user.profile else None
            }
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

        assignment_history = instance.assign_by or {}
        def get_assigned_users(users, assignment_type):
            history = assignment_history.get(assignment_type, {})
            result = []
            for assigned_user in users:
                user_data = get_user_data(assigned_user)
                assignment = history.get(str(assigned_user.id))
                assigned_by_id = None
                assigned_at = None

                # New assignment format
                if isinstance(assignment, dict):
                    assigned_by_id = assignment.get('user_id')
                    assigned_at = assignment.get('assigned_at')

                # Old assignment format support
                elif assignment is not None:
                    assigned_by_id = assignment

                assigner = None

                if assigned_by_id:
                    assigner = User.objects.filter(
                        id=assigned_by_id
                    ).select_related('profile').first()

                user_data['assigned_by'] = get_user_data(assigner)
                user_data['assigned_at'] = assigned_at

                result.append(user_data)

            return result
        team_leaders = get_assigned_users(
            instance.team_leaders.select_related('profile').all(),
            'team_leaders'
        )
        developers = get_assigned_users(
            instance.developers.select_related('profile').all(),
            'developers'
        )
        request = self.context.get('request')
        profile_name = (
            request.user.profile.name.strip().casefold().replace(" ", "")
            if request and request.user.profile
            else ""
        )

        data = {
            'id': instance.id,
            'project': {
                'id': project.id,
                'project_title': project.project_title,
                'description': project.description,
                'manager': get_user_data(project.manager),
                'start_date': project.start_date,
                'date_of_completion': project.date_of_completion,
                'project_type': project_type,
                'project_status': project_status
            }
        }

        # Existing role-based visibility unchanged
        if team_leaders and profile_name != 'teamleader':
            data['team_leaders'] = team_leaders

        if developers:
            data['developers'] = developers

        # Modified details before created details
        if instance.modified_by:
            data['modified_by'] = get_user_data(instance.modified_by)
            data['modified_at'] = instance.modified_at

        # Created details always at the end
        data['created_by'] = get_user_data(instance.created_by)
        data['created_at'] = instance.created_at

        return data

    @transaction.atomic
    def create(self, validated_data):
        request = self.context['request']
        user = request.user
        profile_name = (
            user.profile.name.strip().casefold().replace(" ", "")
            if user.profile else ""
        )
        team_leaders = validated_data.pop('team_leaders', [])
        developers = validated_data.pop('developers', [])
        project_id = validated_data.pop('project')

        mapping, created = ProjectMapping.objects.get_or_create(
            project_id=project_id,
            defaults={
                'created_by': user,
                'assign_by': {
                    'team_leaders': {},
                    'developers': {}
                }
            }
        )

        assign_by = mapping.assign_by or {
            'team_leaders': {},
            'developers': {}
        }
        assign_by.setdefault('team_leaders', {})
        assign_by.setdefault('developers', {})
        # Same timestamp for users assigned in this request
        assigned_at = timezone.now().isoformat()

        if team_leaders:
            mapping.team_leaders.add(*team_leaders)
            for team_leader in team_leaders:
                assign_by['team_leaders'][str(team_leader.id)] = {
                    'user_id': user.id,
                    'assigned_at': assigned_at
                }

        if developers:

            mapping.developers.add(*developers)

            for developer in developers:
                assign_by['developers'][str(developer.id)] = {
                    'user_id': user.id,
                    'assigned_at': assigned_at
                }

        mapping.assign_by = assign_by
        if not created:
            mapping.modified_by = user
            mapping.save(
                update_fields=[
                    'assign_by',
                    'modified_by',
                    'modified_at'
                ]
            )
        else:
            mapping.save(update_fields=['assign_by'])
        if profile_name != "teamleader" and team_leaders:
            transaction.on_commit(
                lambda: send_team_leader_project_email(
                    mapping.id, user.id
                )
            )
        return mapping

    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context['request']
        user = request.user
        team_leaders = validated_data.pop('team_leaders', None)
        developers = validated_data.pop('developers', None)
        project_id = validated_data.pop('project', None)

        if project_id is not None and project_id != instance.project_id:
            raise serializers.ValidationError({
                "project": "Project cannot be changed in an existing mapping."
            })

        updated = False

        assign_by = instance.assign_by or {
            'team_leaders': {},
            'developers': {}
        }

        assign_by.setdefault('team_leaders', {})
        assign_by.setdefault('developers', {})

        assigned_at = timezone.now().isoformat()

        if team_leaders:

            instance.team_leaders.add(*team_leaders)

            for team_leader in team_leaders:
                assign_by['team_leaders'][str(team_leader.id)] = {
                    'user_id': user.id,
                    'assigned_at': assigned_at
                }

            updated = True

        if developers:

            instance.developers.add(*developers)

            for developer in developers:
                assign_by['developers'][str(developer.id)] = {
                    'user_id': user.id,
                    'assigned_at': assigned_at
                }

            updated = True

        if updated:

            instance.assign_by = assign_by
            instance.modified_by = user

            instance.save(
                update_fields=[
                    'assign_by',
                    'modified_by',
                    'modified_at'
                ]
            )

        return instance

        
    # def to_representation(self, instance):
    #     project = instance.project

    #     project_type = (
    #         {
    #             'id': project.project_type.id,
    #             'name': project.project_type.name,
    #             'is_default': project.project_type.is_default
    #         }
    #         if project.project_type else None
    #     )

    #     project_status = (
    #         {
    #             'id': project.project_status.id,
    #             'name': project.project_status.name,
    #             'is_default': project.project_status.is_default
    #         }
    #         if project.project_status else None
    #     )

    #     # Common User representation
    #     def get_user_data(user):
    #         return {
    #             'id': user.id,
    #             'first_name': user.first_name,
    #             'last_name': user.last_name,
    #             'email': user.email,
    #             'profile': {
    #                 'id': user.profile.id,
    #                 'name': user.profile.name,
    #                 'is_default': user.profile.is_default
    #             } if user.profile else None
    #         }

    #     creator = instance.created_by

    #     data = {
    #         'id': instance.id,

    #         'project': {
    #             'id': project.id,
    #             'project_title': project.project_title,
    #             'description': project.description,
    #             'manager': get_user_data(project.manager) if project.manager else None,
    #             'start_date': project.start_date,
    #             'date_of_completion': project.date_of_completion,
    #             'project_type': project_type,
    #             'project_status': project_status
    #         },
    #         'assign_by': instance.assign_by or {},
    #     }
    #     team_leaders = [
    #         get_user_data(user)
    #         for user in instance.team_leaders.select_related('profile').all()
    #     ]

    #     developers = [
    #         get_user_data(user)
    #         for user in instance.developers.select_related('profile').all()
    #     ]
    #     # Add only non-empty lists
    #     # if team_leaders:
    #     #     data['team_leaders'] = team_leaders

    #     # if developers:
    #     #     data['developers'] = developers

    #     request = self.context.get('request')
    #     profile_name = (
    #         request.user.profile.name.strip().casefold().replace(" ", "")
    #         if request and request.user.profile
    #         else ""
    #     )

    #     # Team Leaders should not see team_leaders in response
    #     if team_leaders and profile_name != 'teamleader':
    #         data['team_leaders'] = team_leaders

    #     # Developers should be visible to all permitted roles
    #     if developers:
    #         data['developers'] = developers

    #     data['created_by'] = get_user_data(creator) if creator else None
    #     data['created_at'] = instance.created_at
    #     if instance.modified_by:
    #         data['modified_by'] = get_user_data(instance.modified_by)
    #         data['modified_at'] = instance.modified_at

    #     return data

        
        # data['created_by'] = get_user_data(creator) if creator else None
        # data['created_at'] = instance.created_at

        # return data

    # @transaction.atomic
    # def create(self, validated_data):
    #     request = self.context['request']
    #     user = request.user

    #     profile_name = (
    #         user.profile.name.strip().casefold().replace(" ", "")
    #         if user.profile else ""
    #     )

    #     team_leaders = validated_data.pop('team_leaders', [])
    #     developers = validated_data.pop('developers', [])
    #     project_id = validated_data.pop('project')

    #     mapping, created = ProjectMapping.objects.get_or_create(
    #         project_id=project_id,
    #         defaults={
    #             'created_by': user,
    #             'assign_by': {
    #                 'team_leaders': {},
    #                 'developers': {}
    #             }
    #         }
    #     )

    #     # Existing assignment history preserve karo
    #     assign_by = mapping.assign_by or {
    #         'team_leaders': {},
    #         'developers': {}
    #     }

    #     assign_by.setdefault('team_leaders', {})
    #     assign_by.setdefault('developers', {})

    #     if team_leaders:
    #         mapping.team_leaders.add(*team_leaders)

    #         for team_leader in team_leaders:
    #             assign_by['team_leaders'][str(team_leader.id)] = user.id

    #     if developers:
    #         mapping.developers.add(*developers)

    #         for developer in developers:
    #             assign_by['developers'][str(developer.id)] = user.id

    #     mapping.assign_by = assign_by

    #     if not created:
    #         mapping.modified_by = user
    #         mapping.save(
    #             update_fields=[
    #                 'assign_by',
    #                 'modified_by',
    #                 'modified_at'
    #             ]
    #         )
    #     else:
    #         mapping.save(update_fields=['assign_by'])

    #     if profile_name != "teamleader" and team_leaders:
    #         transaction.on_commit(
    #             lambda: send_team_leader_project_email(
    #                 mapping.id, user.id
    #             )
    #         )

    #     return mapping

    # @transaction.atomic
    # def update(self, instance, validated_data):
    #     request = self.context['request']
    #     user = request.user
    #     team_leaders = validated_data.pop('team_leaders', None)
    #     developers = validated_data.pop('developers', None)
    #     project_id = validated_data.pop('project', None)
    #     if project_id is not None and project_id != instance.project_id:
    #         raise serializers.ValidationError({
    #             "project": "Project cannot be changed in an existing mapping."
    #         })
    #     updated = False
    #     assign_by = instance.assign_by or {
    #         'team_leaders': {},
    #         'developers': {}
    #     }

    #     assign_by.setdefault('team_leaders', {})
    #     assign_by.setdefault('developers', {})

    #     if team_leaders:
    #         instance.team_leaders.add(*team_leaders)

    #         for team_leader in team_leaders:
    #             assign_by['team_leaders'][str(team_leader.id)] = user.id

    #         updated = True

    #     if developers:
    #         instance.developers.add(*developers)

    #         for developer in developers:
    #             assign_by['developers'][str(developer.id)] = user.id

    #         updated = True

    #     if updated:
    #         instance.assign_by = assign_by
    #         instance.modified_by = user

    #         instance.save(
    #             update_fields=[
    #                 'assign_by',
    #                 'modified_by',
    #                 'modified_at'
    #             ]
    #         )

    #     return instance

    

    # @transaction.atomic
    # def create(self, validated_data):
    #     request = self.context['request']
    #     user = request.user

    #     profile_name = (
    #         user.profile.name.strip().casefold().replace(" ", "")
    #         if user.profile else ""
    #     )

    #     team_leaders = validated_data.pop('team_leaders', [])
    #     developers = validated_data.pop('developers', [])
    #     project_id = validated_data.pop('project')

    #     mapping, created = ProjectMapping.objects.get_or_create(
    #         project_id=project_id,
    #         defaults={
    #             'created_by': user
    #         }
    #     )

    #     if team_leaders:
    #         mapping.team_leaders.add(*team_leaders)

    #     if developers:
    #         mapping.developers.add(*developers)

    #     if not created:
    #         mapping.modified_by = user
    #         mapping.save(
    #             update_fields=['modified_by', 'modified_at']
    #         )

    #     if profile_name != "teamleader" and team_leaders:
    #         transaction.on_commit(
    #             lambda: send_team_leader_project_email(
    #                 mapping.id, user.id
    #             )
    #         )

    #     return mapping

    # @transaction.atomic
    # def update(self, instance, validated_data):
    #     request = self.context['request']
    #     user = request.user

    #     team_leaders = validated_data.pop('team_leaders', None)
    #     developers = validated_data.pop('developers', None)
    #     project_id = validated_data.pop('project', None)

    #     if project_id is not None and project_id != instance.project_id:
    #         raise serializers.ValidationError({
    #             "project": "Project cannot be changed in an existing mapping."
    #         })

    #     updated = False

    #     if team_leaders:
    #         instance.team_leaders.add(*team_leaders)
    #         updated = True

    #     if developers:
    #         instance.developers.add(*developers)
    #         updated = True

    #     if updated:
    #         instance.modified_by = user
    #         instance.save(
    #             update_fields=['modified_by', 'modified_at']
    #         )

    #     return instance

    # @transaction.atomic
    # def create(self, validated_data):
    #     request = self.context['request']
    #     user = request.user

    #     profile_name = (
    #         user.profile.name.strip().casefold().replace(" ", "")
    #         if user.profile else ""
    #     )

    #     team_leaders = validated_data.pop('team_leaders', [])
    #     developers = validated_data.pop('developers', [])
    #     project_id = validated_data.pop('project')

    #     created_by = validated_data.pop('created_by', user)
    #     modified_by = validated_data.pop('modified_by', user)

    #     mapping, created = ProjectMapping.objects.get_or_create(
    #         project_id=project_id,
    #         defaults={
    #             **validated_data,
    #             'created_by': created_by,
    #             'assign_by': user
    #         }
    #     )

    #     if team_leaders:
    #         mapping.team_leaders.add(*team_leaders)

    #     if developers:
    #         mapping.developers.add(*developers)

    #     if not created:
    #         mapping.modified_by = modified_by
    #         mapping.save(update_fields=['modified_by', 'modified_at'])

    #     if profile_name != "teamleader" and team_leaders:
    #         transaction.on_commit(
    #             lambda: send_team_leader_project_email(mapping.id, user.id)
    #         )

    #     return mapping
    # @transaction.atomic
    # def update(self, instance, validated_data):
    #     team_leaders = validated_data.pop('team_leaders', None)
    #     developers = validated_data.pop('developers', None)
    #     project_id = validated_data.pop('project', None)

    #     if project_id is not None and project_id != instance.project_id:
    #         raise serializers.ValidationError({
    #             "project": "Project cannot be changed in an existing mapping."
    #         })

    #     for attr, value in validated_data.items():
    #         setattr(instance, attr, value)

    #     if team_leaders:
    #         instance.team_leaders.add(*team_leaders)

    #     if developers:
    #         instance.developers.add(*developers)

    #     instance.save()

    #     return instance


class ProjectTaskSerializer(serializers.ModelSerializer):
    project = serializers.PrimaryKeyRelatedField(queryset=Project.objects.all(),required=True,
    pk_field=StrictIntegerField(),
    error_messages={
        'incorrect_type': 'Project must be an integer ID.',
        'does_not_exist': 'Project with ID "{pk_value}" does not exist. Please enter a valid project ID.' })
    assign_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),required=True )
    title = serializers.CharField(required=True,allow_blank=False,allow_null=False)
    description = serializers.CharField(required=True,allow_blank=False,allow_null=False) 
    status = serializers.JSONField(required=False,write_only=True)

    # status = serializers.PrimaryKeyRelatedField(queryset=TaskStatus.objects.all(),required=False,
    # allow_null=True, pk_field=StrictIntegerField(),
    # error_messages={
    #     'incorrect_type': 'Status must be an integer ID.',
    #     'does_not_exist': 'Task Status with ID "{pk_value}" does not exist. Please enter a valid status ID.'})   
    updated_at = serializers.DateTimeField(
    source='modified_at',
    read_only=True)
    updated_by = serializers.SerializerMethodField(read_only=True)
    # modified_at = serializers.DateTimeField(read_only=True)
    # modified_by = serializers.SerializerMethodField(read_only=True)
    class Meta:
        model = ProjectTask
        fields = ['id','title','description','status','deadline_date',
                  'completion_date','is_deleted','project','assign_to','assign_by',
                  'created_at','created_by','updated_at','updated_by',]
            
        read_only_fields = ['id','is_deleted','assign_by','created_at','created_by',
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

    def validate_status(self, value):
        if value is None:
            return None
        return validate_name_or_integer_id(
            value, Status, "Task Status"
        )

    # def validate_status(self, value):
    #     if value is None:
    #         return None

    #     return validate_name_or_integer_id(
    #         value, TaskStatus, "Task Status"
    #     )


    def validate_assign_to(self, value):
        if value.status != 'Active':
            raise serializers.ValidationError(
                f"User with ID {value.id} is inactive."
            )
        profile_name = (
            value.profile.name.strip().casefold().replace(" ", "")
            if value.profile else ""
        )
        if profile_name not in ['developer', 'teamleader']:
            raise serializers.ValidationError(
                "Tasks can only be assigned to Developer or Team Leader users."
            )
        return value
    

    def validate(self, attrs):
        project = attrs.get(
            'project',
            self.instance.project if self.instance else None
        )
        title = attrs.get(
            'title',
            self.instance.title if self.instance else None
        )

        request = self.context.get('request')
        profile_name = (
            request.user.profile.name.strip().casefold().replace(" ", "")
            if request and request.user.profile else ""
        )


        # Developer can update only status
        if self.instance and profile_name == 'developer':
            allowed_fields = {'status'}

            invalid_fields = set(attrs.keys()) - allowed_fields

            if invalid_fields:
                raise serializers.ValidationError({
                    field: 'You do not have permission to update this field.'
                    for field in invalid_fields
                })

        # Team Leader update permissions
        if self.instance and profile_name == 'teamleader':
            is_mapped = ProjectMapping.objects.filter(
                project=self.instance.project,
                team_leaders=request.user
            ).exists()

            is_full_access_teamleader = (
                self.instance.created_by_id == request.user.id
                and is_mapped
            )

            if not is_full_access_teamleader:
                allowed_fields = {'status'}

                invalid_fields = set(attrs.keys()) - allowed_fields

                if invalid_fields:
                    raise serializers.ValidationError({
                        field: 'You do not have permission to update this field.'
                        for field in invalid_fields
                    })      
        # Team Leader can create tasks only in mapped projects.
        # During update, assigned Team Leader can update status.
        if profile_name == 'teamleader' and project:
            is_mapped = ProjectMapping.objects.filter(
                project=project,
                team_leaders=request.user
            ).exists()

            is_assigned = (
                self.instance is not None
                and self.instance.assign_to_id == request.user.id
            )

            if not is_mapped and not is_assigned:
                raise serializers.ValidationError({
                    'project': 'You are not assigned to this project.'
                })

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
                project=project,
                title__iexact=title
            )

            if self.instance:
                queryset = queryset.exclude(id=self.instance.id)

            if queryset.exists():
                raise serializers.ValidationError({
                    'title': 'This task title already exists in this project.'
                })

         # Parent Task cannot be Completed if any active SubTask is incomplete
        requested_status = attrs.get('status')
        if (
            self.instance
            and requested_status
            and requested_status.name.strip().casefold() == 'completed'
        ):
            active_subtasks = self.instance.sub_tasks.filter(
                is_deleted=False
            )

            if (
                active_subtasks.exists()
                and active_subtasks.exclude(
                    status__name__iexact='Completed'
                ).exists()
            ):
                raise serializers.ValidationError({
                    'status': (
                        'Task cannot be marked as Completed because '
                        'all active SubTasks are not completed.'
                    )
                })

        return attrs

    def create(self, validated_data):
        request = self.context.get('request')
        validated_data['assign_by'] = request.user
        return super().create(validated_data)

    def update(self, instance, validated_data):
        request = self.context.get('request')
        new_assign_to = validated_data.get('assign_to')
        if new_assign_to and new_assign_to.id != instance.assign_to_id:
            instance.assign_by = request.user
        return super().update(instance, validated_data)


    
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

        # Assign To details
        # data['assign_to'] = [self.get_user_details(user)for user in instance.assign_to.all()]
        data['assign_to'] = self.get_user_details(instance.assign_to)
        data['assign_by'] = self.get_user_details(instance.assign_by)
        # Created By details
        data['created_by'] = self.get_user_details(instance.created_by)
        # Comments only during GET and if comments exist
        if request and request.method == 'GET':
            comments = instance.comments.filter(
                subtask__isnull=True
            )

            if comments.exists():
                data['comments'] = [
                    {
                        'id': comment.id,
                        'comment': comment.comment
                    }
                    for comment in comments
                ]
            else:
                data.pop('comments', None)
        else:
            data.pop('comments', None)

        # data['comments'] = [
        #     {
        #         'id': comment.id,
        #         'comment': comment.comment
        #     }
        #     for comment in instance.comments.filter(
        #         subtask__isnull=True
        #     )
        # ]

        # data['comments'] = TaskCommentSerializer(
        #     instance.comments.filter(subtask__isnull=True),
        #     many=True,
        #     context=self.context
        # ).data

        # Updated By details - only during UPDATE
        # if not request or request.method != 'POST':
        #     data['updated_by'] = self.get_user_details(instance.modified_by)

        # Updated details only if Task is modified
        # if instance.modified_by:
        #     data['updated_by'] = self.get_user_details(instance.modified_by)
        #     data['updated_at'] = instance.updated_at
        # else:
        #     data.pop('updated_by', None)
        #     data.pop('updated_at', None)

        if instance.modified_by:
            data['updated_by'] = self.get_user_details(instance.modified_by)
            data['updated_at'] = instance.modified_at
        else:
            data.pop('updated_by', None)
            data.pop('updated_at', None)

        ordered_data = {}
        for key, value in data.items():
            if key == 'assign_to':
                ordered_data['assign_to'] = value
                ordered_data['status'] = data['status']
                ordered_data['is_deleted'] = data['is_deleted']

            elif key not in ['status', 'is_deleted']:
                ordered_data[key] = value

        return ordered_data


class TaskCommentSerializer(serializers.ModelSerializer):
    task = serializers.PrimaryKeyRelatedField(
        queryset=ProjectTask.objects.filter(is_deleted=False),
        required=False,
        allow_null=True
    )

    subtask = serializers.PrimaryKeyRelatedField(
        queryset=ProjectSubTask.objects.filter(is_deleted=False),
        required=False,
        allow_null=True,
        error_messages={
            'does_not_exist': 'SubTask ID "{pk_value}" does not exist enter valid SubTask ID.',
            'incorrect_type': 'SubTask ID must be a valid integer.'
        }   
    )

    # user = serializers.PrimaryKeyRelatedField(read_only=True)

    comment = serializers.CharField(
        required=True,
        allow_blank=False,
        allow_null=False
    )

    class Meta:
        model = TaskComment
        fields = ['id',
        'task',
        'subtask',
        'comment',
        'created_by',
        'created_at',
        'modified_by',
        'modified_at']
        read_only_fields = ['id', 'created_by','created_at', 'modified_by', 'modified_at']

    def validate_comment(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "Comment is required."
            )

        return value

    def validate(self, attrs):
        task = attrs.get('task')
        subtask = attrs.get('subtask')

        if not task and not subtask:
            raise serializers.ValidationError({
                'task': 'Task ID or Subtask ID is required.'
            })

        if task and subtask and subtask.task_id != task.id:
            raise serializers.ValidationError({
                'subtask': 'This Subtask does not belong to the selected Task.'
            })

        return attrs

    def to_representation(self, instance):
        request = self.context.get('request')
        data = super().to_representation(instance)

        # Task details only if Task is linked
        if instance.task:
            data['task'] = {
                'id': instance.task.id,
                'title': instance.task.title
            }
        else:
            data.pop('task', None)

        # Subtask details only if Subtask is linked
        if instance.subtask:
            data['subtask'] = {
                'id': instance.subtask.id,
                'title': instance.subtask.title
            }
        else:
            data.pop('subtask', None)

        data['created_by'] = {
            'id': instance.created_by.id,
            'first_name': instance.created_by.first_name,
            'last_name': instance.created_by.last_name,
            'email': instance.created_by.email,
            'profile': {
                'id': instance.created_by.profile.id,
                'name': instance.created_by.profile.name,
                'is_default': instance.created_by.profile.is_default
            } if instance.created_by.profile else None
        } if instance.created_by else None

        data['modified_by'] = {
            'id': instance.modified_by.id,
            'first_name': instance.modified_by.first_name,
            'last_name': instance.modified_by.last_name,
            'email': instance.modified_by.email,
            'profile': {
                'id': instance.modified_by.profile.id,
                'name': instance.modified_by.profile.name,
                'is_default': instance.modified_by.profile.is_default
            } if instance.modified_by.profile else None
        } if instance.modified_by else None

        data['created_at'] = instance.created_at
        data['modified_at'] = instance.modified_at

        # POST par modified details hide rahengi
        if request and request.method == 'POST':
            data.pop('modified_by', None)
            data.pop('modified_at', None)

        # data['user'] = {
        #     'id': instance.user.id,
        #     'first_name': instance.user.first_name,
        #     'last_name': instance.user.last_name,
        #     'email': instance.user.email
        # } if instance.user else None

        data = {
            'id': data['id'],
            'comment': data['comment'],
            **{key: value for key, value in data.items()
            if key not in ['id', 'comment']}
        }

        return data


class ProjectSubTaskSerializer(serializers.ModelSerializer):
    task = serializers.PrimaryKeyRelatedField(
        queryset=ProjectTask.objects.filter(is_deleted=False),
        required=True,
        pk_field=StrictIntegerField(),
        error_messages={
            'incorrect_type': 'Task must be an integer ID.',
            'does_not_exist': 'Task does not exist. Please enter a valid task ID.'
        }
    )
    assign_to = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=True,
        pk_field=StrictIntegerField()
    )

    title = serializers.CharField(
        required=True,
        allow_blank=False,
        allow_null=False
    )

    description = serializers.CharField(
        required=True,
        allow_blank=False,
        allow_null=False
    )

    status = serializers.JSONField(
        required=False,
        write_only=True
    )

    modified_at = serializers.DateTimeField(read_only=True)
    modified_by = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = ProjectSubTask
        fields = ['id','task','title','description','status','deadline_date','completion_date','is_deleted',
            'assign_to','assign_by', 'created_by','created_at','modified_by','modified_at']
        read_only_fields = ['id','is_deleted','assign_by','created_by','created_at','modified_by','modified_at']

    def validate_title(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "SubTask title is required."
            )

        return value

    def validate_description(self, value):
        value = value.strip()

        if not value:
            raise serializers.ValidationError(
                "SubTask description is required."
            )

        return value

    def validate_assign_to(self, value):
        if value.status != 'Active':
            raise serializers.ValidationError(
                "You cannot assign a SubTask to an inactive user."
            )

        profile_name = (
            value.profile.name.strip().casefold().replace(" ", "")
            if value.profile else ""
        )

        if profile_name != 'developer':
            raise serializers.ValidationError(
                "SubTasks can only be assigned to Developer users."
            )

        return value

    def validate_status(self, value):
        if value is None:
            return None

        return validate_name_or_integer_id(
            value,
            Status,
            "Task Status"
        )

    def validate(self, attrs):
        task = attrs.get(
            'task',
            self.instance.task if self.instance else None
        )
        title = attrs.get(
            'title',
            self.instance.title if self.instance else None
        )

        if task and title:
            queryset = ProjectSubTask.objects.filter(
                task=task,
                title__iexact=title
            )

            if self.instance:
                queryset = queryset.exclude(id=self.instance.id)

            if queryset.exists():
                raise serializers.ValidationError({
                    'title': "A SubTask with this title already exists for this task."
                })

        return attrs

    def create(self, validated_data):
        request = self.context.get('request')
        validated_data['assign_by'] = request.user
        return super().create(validated_data)

    def update(self, instance, validated_data):
        request = self.context.get('request')
        new_assign_to = validated_data.get('assign_to')
        if new_assign_to and new_assign_to.id != instance.assign_to_id:
            instance.assign_by = request.user
        return super().update(instance, validated_data)

    def get_user_details(self, user):
        if not user:
            return None

        profile = getattr(user, 'profile', None)

        return {
            'id': user.id,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'email': user.email,
            'profile': {
                'id': profile.id,
                'name': profile.name,
                'is_default': profile.is_default
            } if profile else None
        }

    def get_modified_by(self, obj):
        return self.get_user_details(obj.modified_by)

    
    def to_representation(self, instance):
        data = {
            'id': instance.id,
            'title': instance.title,
            'description': instance.description,

            'task': {
                'id': instance.task.id,
                'title': instance.task.title,
                'project': {
                    'id': instance.task.project.id,
                    'project_title': instance.task.project.project_title
                } if instance.task.project else None
            } if instance.task else None,

            'status': (
                {
                    'id': instance.status.id,
                    'name': instance.status.name,
                    'is_default': instance.status.is_default
                }
                if instance.status else None
            ),

            'assign_to': self.get_user_details(instance.assign_to),
            'assign_by': self.get_user_details(instance.assign_by),
            'deadline_date': instance.deadline_date,
            'completion_date': instance.completion_date,
            'is_deleted': instance.is_deleted,
            'created_by': self.get_user_details(instance.created_by),
            'created_at': instance.created_at
        }
        comments = [
            {'id': comment.id, 'comment': comment.comment}
            for comment in instance.comments.all()
        ]

        if comments:
            data['comments'] = comments
        if instance.modified_by:
            data['modified_by'] = self.get_user_details(
                instance.modified_by
            )
            data['modified_at'] = instance.modified_at
        return data


       

      


   









    




    



                    
                    
    










                    
                    
            
                    
                    
                
                  
                    





















