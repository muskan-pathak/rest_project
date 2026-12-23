from django.db import models
from django.conf import settings
from django.contrib.auth.models import AbstractUser,Permission

class BaseModel(models.Model):
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.SET_NULL,
        related_name="%(class)s_created",null=True,blank=True) 
    created_at = models.DateTimeField(auto_now_add=True,blank=True,null=True)     
    modified_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.SET_NULL,
        related_name="%(class)s_modified",null=True,blank=True)   
    modified_at = models.DateTimeField(auto_now=True,blank=True,null=True)

    class Meta:
        abstract = True

class Status(BaseModel):
    name = models.CharField(max_length=100, unique=True)
    is_default = models.BooleanField(default=False)

    def __str__(self):
        return self.name
 

class User(AbstractUser,BaseModel):
    email = models.EmailField(unique = True, null=True, blank=True)
    username = models.CharField(max_length=150,unique= True, null = True, blank = True,default=None)
    gender_choices = [
        ('Male', 'Male'),
        ('Female', 'Female'),
        ('Other', 'Other'),]

    Blood_Group_Choices = [
        ('A+', 'A+'),
        ('A-', 'A-'),
        ('B+', 'B+'),
        ('B-', 'B-'),
        ('AB+', 'AB+'),
        ('AB-', 'AB-'),
        ('O+', 'O+'),
        ('O-', 'O-'),]          

    Status_Choices = [
        ('Active', 'Active'),
        ('Inactive', 'Inactive'),]

    profile = models.ForeignKey('Profile',on_delete=models.SET_NULL,null=True,blank=True,related_name='users')   
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=12, choices=gender_choices, blank = True, null= True)
    nationality = models.CharField(max_length=100, blank=True, null=True)
    image = models.ImageField(upload_to='profile_images/',null=True, blank=True)
    blood_group = models.CharField(max_length=3, choices= Blood_Group_Choices, blank=True,null=True)
    phone = models.CharField(max_length=15, blank=True, null=True)
    # permanent_address = models.TextField(blank=True, null= True)
    # current_address = models.TextField(blank=True,null=True)
    emergency_contact_name = models.CharField(max_length=100, blank=True,null=True)
    emergency_contact_number = models.CharField(max_length=15, blank=True,null=True)
    emergency_contact_relationship = models.CharField(max_length=50, blank=True, null=True)
    status = models.CharField(max_length=10, choices=Status_Choices, default='Active',blank=True, null=True)
    otp_hash = models.CharField(max_length=128, blank=True, null=True) 
    otp_created_at = models.DateTimeField(null=True, blank=True)
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    otp_request_count = models.PositiveIntegerField(default=0,null=True, blank=True)
    otp_request_window_start = models.DateTimeField(null= True, blank = True)

    def __str__(self):
        return self.email

class UserAddress(BaseModel):
    user = models.ForeignKey(User,on_delete=models.SET_NULL,
        related_name="addresses",null=True,blank=True )
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    country = models.CharField(max_length=100)
    zipcode = models.CharField(max_length=20)
    is_primary = models.BooleanField(default=False)
    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(is_primary=True),
                name="unique_primary_user_address"
            )
        ]

    def __str__(self):
        return self.address or f"Address.{self.pk}"


class ContactInfo(BaseModel):
    CONTACT_TYPE_CHOICES = [
        ('Email', 'Email'),
        ('Phone', 'Phone'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='contactinfo'
    )

    contact_type = models.CharField(
        max_length=10,
        choices=CONTACT_TYPE_CHOICES
    )

    email = models.EmailField(
        unique=True,
        null=True,
        blank=True
    )

    phone = models.CharField(
        max_length=15,
        null=True,
        blank=True
    )

    is_primary = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'contact_type'],
                condition=models.Q(is_primary=True),
                name='unique_primary_contactinfo_per_type'
            )
        ]

    def __str__(self):
        value = self.email if self.contact_type == 'Email' else self.phone
        return f"{self.user.username if self.user else 'No User'} - {value}"

# class Communication(BaseModel):
#     COMMUNICATION_TYPE_CHOICES = [
#         ('Email', 'Email'),
#         ('Phone', 'Phone'),
#     ]
#     user = models.ForeignKey(
#         User,
#         on_delete=models.SET_NULL,null=True,blank=True,
#         related_name='communications'
#     )
#     communication_type = models.CharField(max_length=10,choices=COMMUNICATION_TYPE_CHOICES)
#     email = models.EmailField(unique=True,null=True,blank=True)
#     phone = models.CharField(max_length=15, null=True, blank=True)
#     is_primary = models.BooleanField(default=False)
#     class Meta:
#         constraints = [
#             models.UniqueConstraint(
#                 fields=['user', 'communication_type'],
#                 condition=models.Q(is_primary=True),
#                 name='unique_primary_communication_per_type'
#             )
#         ]

#     def __str__(self):
#         return f"{self.user.username} - {self.communication_type}: {self.value}"


    
class Profile(BaseModel):
    name = models.CharField(max_length=100, unique=True)
    is_default = models.BooleanField(default=False)
    permissions = models.ManyToManyField(
        Permission,
        blank=True,
        related_name="profiles"
    )
    permissions_configured = models.BooleanField(default=False)
    # Dynamic permissions
    # permissions = models.JSONField(default=list, blank=True)
    class Meta:
        ordering = ['-id']
    def __str__(self):
        return self.name
    
class Client(BaseModel):
    STATUS_CHOICES = [
        ('Active', 'Active'),
        ('Inactive', 'Inactive'),]
    first_name = models.CharField(max_length=100, null= True, blank= True)
    last_name = models.CharField(max_length=100, null= True, blank= True)
    address = models.TextField(null= True, blank= True)
    country = models.CharField(max_length=100, null= True, blank= True)
    contact_number = models.CharField(max_length=15, null= True, blank= True)
    email = models.EmailField(unique=True,null=True, blank=True)
    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default='Active',
        null=True, blank=True
    )

    def __str__(self):
        return f"{self.first_name} {self.last_name}"


class Project(BaseModel):
    project_title = models.CharField(max_length= 100,null=True, blank=True)
    project_type = models.ForeignKey('ProjectType',on_delete=models.PROTECT,related_name='projects',null=True,blank=True)
    description = models.TextField(null = True,blank=True)
    start_date = models.DateField(null=True, blank=True)
    date_of_completion = models.DateField(null=True, blank=True)
    project_status = models.ForeignKey('Status',on_delete=models.PROTECT,related_name='projects',null=True,blank=True)
    
    

#     project_status_new = models.ForeignKey(
#     'Status',
#     on_delete=models.PROTECT,
#     related_name='new_projects',
#     null=True,
#     blank=True
# )  
    client = models.ForeignKey( # project kis client ke liye h
        'Client',on_delete=models.PROTECT,related_name='projects',null=True, blank=True)
    client_user = models.ForeignKey('User',on_delete=models.PROTECT,related_name='client_user_projects',
    null=True,blank=True)
    manager = models.ForeignKey( # project ka manager (in user)
        'User',on_delete=models.PROTECT,related_name='managed_projects',null=True, blank=True)
    is_deleted = models.BooleanField(default=False)
     
    def __str__(self):
        return f"{self.project_title}"

class ProjectType(BaseModel):
    name = models.CharField(max_length=100, unique=True)
    is_default = models.BooleanField(default=False)

    def __str__(self):
        return self.name


# class ProjectStatus(BaseModel):
#     name = models.CharField(max_length=100, unique=True)
#     is_default = models.BooleanField(default=False)

#     def __str__(self):
#         return self.name


class ProjectAttachment(models.Model):
    project = models.ForeignKey('Project',on_delete=models.CASCADE,related_name="attachments")
    file = models.FileField(upload_to='project_attachments/')
    file_name = models.CharField(max_length=250,null=True,blank=True)

    def __str__(self):
        return self.file.name

class ProjectMapping(BaseModel):
    # project = models.ForeignKey(Project,on_delete=models.CASCADE,
    #     null=True,blank=True,related_name='project_mappings')
    project = models.OneToOneField(Project,on_delete=models.CASCADE,related_name='project_mapping')
    assign_by = models.JSONField(
        default=dict,
        blank=True
    )
    team_leaders = models.ManyToManyField(User,related_name='mapped_projects',blank=True)
    developers = models.ManyToManyField(User,
    related_name='mapped_developer_projects',blank=True)
     
    def __str__(self):
        return f"Mapping for Project {self.project_id}"


class ProjectTask(BaseModel): 
    project = models.ForeignKey('Project',on_delete=models.PROTECT,related_name='tasks',null=True,blank=True) 
    # assign_to = models.ManyToManyField(User,related_name='assigned_tasks',blank=True)         
    assign_to = models.ForeignKey('User',on_delete=models.PROTECT,related_name='assigned_tasks',null=True,blank=True)
    assign_by = models.ForeignKey(User,on_delete=models.SET_NULL,related_name='project_tasks_assigned',null=True,blank=True)
    title = models.CharField(max_length=200, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    status = models.ForeignKey(
    'Status',
    on_delete=models.PROTECT,
    related_name='tasks',
    null=True,
    blank=True
)

#     status = models.ForeignKey('TaskStatus',on_delete=models.PROTECT,related_name='tasks',null=True,blank=True)
#     status_new = models.ForeignKey(
#     'Status',
#     on_delete=models.PROTECT,
#     related_name='new_tasks',
#     null=True,
#     blank=True
# )
    deadline_date = models.DateField(null=True, blank=True)
    completion_date = models.DateField(null=True, blank=True)
    is_deleted = models.BooleanField(default=False)
    class Meta:
        constraints = [models.UniqueConstraint(fields=['project', 'title'],name='unique_task_title_per_project')]
              
    def __str__(self):
        return self.title or f"Task {self.id}"

# class TaskStatus(BaseModel):
#     name = models.CharField(max_length=100, unique=True)
#     is_default = models.BooleanField(default=False)

#     def __str__(self):
#         return self.name


class TaskComment(BaseModel):
    task = models.ForeignKey('ProjectTask',on_delete=models.CASCADE,related_name='comments',null=True,blank=True)
    subtask = models.ForeignKey('ProjectSubTask',on_delete=models.CASCADE,related_name='comments',null=True,blank=True)
    # user = models.ForeignKey('User',on_delete=models.PROTECT,related_name='task_comments',null=True,blank=True)
    comment = models.TextField(null=True,blank=True)
    def __str__(self):
        return f"Comment on Task {self.task_id} by {self.user_id}"


class ProjectSubTask(BaseModel):
    task = models.ForeignKey('ProjectTask',on_delete=models.PROTECT,related_name='sub_tasks')
    assign_to = models.ForeignKey('User',on_delete=models.PROTECT,related_name='assigned_sub_tasks',null=True,blank=True)
    assign_by = models.ForeignKey(User, on_delete=models.SET_NULL,related_name='project_subtasks_assigned',
    null=True,blank=True)
    title = models.CharField(max_length=200, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    status = models.ForeignKey('Status',on_delete=models.PROTECT,related_name='sub_tasks',null=True,blank=True)
    

#     status = models.ForeignKey('TaskStatus',on_delete=models.PROTECT,related_name='sub_tasks',null=True,blank=True)
#     status_new = models.ForeignKey(
#     'Status',
#     on_delete=models.PROTECT,
#     related_name='new_sub_tasks',
#     null=True,
#     blank=True
# )
    deadline_date = models.DateField(null=True, blank=True)
    completion_date = models.DateField(null=True, blank=True)
    is_deleted = models.BooleanField(default=False)
    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['task', 'title'],
                name='unique_subtask_title_per_task'
            )
        ]
    def __str__(self):
        return self.title or f"SubTask {self.id}"



















            
        








