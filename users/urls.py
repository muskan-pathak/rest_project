from django.urls import path
from .views import (UserListCreateAPI,UserDetailAPI,LoginAPIView,SendOTPAPIView,VerifyOTPAPIView,ForgotPasswordAPIView,ResetPasswordAPIView,
ClientListCreateAPI, ClientDetailAPI,ProjectListCreateAPI,ProjectDetailAPI,ProfileListCreateView,
ProfileDetailView,ProfileUsersByIdView,ProfileUsersByNameView,RestoreUserAPI,RestoreClientAPI,RestoreProjectAPI,ProjectTaskListCreateAPI,ProjectTaskDetailAPI,TaskCommentListCreateAPI,TaskCommentDetailAPI,ProjectTypeListCreateView,ProjectTypeDetailView,ProjectMappingListCreateAPI,ProjectMappingDetailAPI,ProjectPercentageAPI,ProjectSubTaskListCreateAPI,ProjectSubTaskDetailAPI,ProjectSubTaskListCreateAPI,ProjectSubTaskDetailAPI,StatusListCreateView,StatusDetailView,MassDeleteAPI,MassUpdateAPI,RestoreTaskAPI,MetaDataAPI,RolePermissionsAPIView)  
urlpatterns = [
    path('users/', UserListCreateAPI.as_view(), name='user-list-create'),
    path('users/<int:pk>/', UserDetailAPI.as_view(), name='user-detail'),
    path('auth/login/', LoginAPIView.as_view(), name='login'),
    path('auth/send-otp/', SendOTPAPIView.as_view(), name='send-otp'),
    path('auth/verify-otp/', VerifyOTPAPIView.as_view(), name='verify-otp'),
    path('auth/forgot-password/', ForgotPasswordAPIView.as_view(), name='forgot-password'),
    path('auth/reset-password/', ResetPasswordAPIView.as_view(), name='reset-password'),
    path('clients/', ClientListCreateAPI.as_view(), name='client-list-create'),
    path('clients/<int:pk>/', ClientDetailAPI.as_view(), name='client-detail'),
    path('projects/', ProjectListCreateAPI.as_view(), name='project-list-create'),
    path('projects/<int:pk>/', ProjectDetailAPI.as_view(), name='project-detail'),
    path('profiles/', ProfileListCreateView.as_view(), name='profile-list-create'),
    path('profiles/by-name/<str:profile_name>/users/', ProfileUsersByNameView.as_view(), name='profile-users-by-name'),
    path('profiles/<int:profile_id>/users/', ProfileUsersByIdView.as_view(), name='profile-users-by-id'),
    path('profiles/<int:pk>/', ProfileDetailView.as_view(), name='profile-detail'),
    path('projects/<int:pk>/attachments/<int:attachment_id>/',ProjectDetailAPI.as_view(),
    name='project-attachment-delete'),
    path('users/restore/',RestoreUserAPI.as_view(),name='restore-users'),
    path('users/restore/<str:ids>/',RestoreUserAPI.as_view(),name='restore-users-by-ids'),
    path('clients/restore/<str:ids>/',RestoreClientAPI.as_view(),name='restore-clients-by-ids'),
    path('clients/restore/',RestoreClientAPI.as_view(),name='restore-clients'),
    path('projects/restore/',RestoreProjectAPI.as_view(),name='restore-projects'),
    path('projects/restore/<str:ids>/',RestoreProjectAPI.as_view(),name='restore-projects-by-ids'),
    path('project-tasks/',ProjectTaskListCreateAPI.as_view(),name='project-task-list-create'),
    path('project-tasks/<int:pk>/',ProjectTaskDetailAPI.as_view(),name='project-task-detail'),
    path('task-comments/',TaskCommentListCreateAPI.as_view(),name='task-comments'),
    path('task-comments/<int:pk>/', TaskCommentDetailAPI.as_view(), name='task-comment-detail'),
    path('project-types/', ProjectTypeListCreateView.as_view(), name='project-type-list-create'),
    path('project-types/<int:pk>/', ProjectTypeDetailView.as_view(), name='project-type-detail'),
    # path('project-statuses/', ProjectStatusListCreateView.as_view(), name='project-status-list-create'),
    # path('project-statuses/<int:pk>/', ProjectStatusDetailView.as_view(), name='project-status-detail'),
    # path('task-statuses/', TaskStatusListCreateView.as_view(), name='task-status-list-create'),
    # path('task-statuses/<int:pk>/', TaskStatusDetailView.as_view(), name='task-status-detail'),
    path("project-mapping/",ProjectMappingListCreateAPI.as_view(),name="project-mapping-list-create"),
    path("project-mapping/<int:pk>/",ProjectMappingDetailAPI.as_view(),name="project-mapping-detail"),
    path('projects/<int:project_id>/percentage/',ProjectPercentageAPI.as_view(),name='project-percentage'),
    path('project-subtasks/',ProjectSubTaskListCreateAPI.as_view(),name='project-subtask-list-create'),
    path('project-subtasks/<int:pk>/',ProjectSubTaskDetailAPI.as_view(),name='project-subtask-detail'),
    path('statuses/', StatusListCreateView.as_view(), name='status-list-create'),
    path('statuses/<int:pk>/', StatusDetailView.as_view(), name='status-detail'),
    path('mass-delete/',MassDeleteAPI.as_view(),name='mass-delete'),
    path('mass-update/',MassUpdateAPI.as_view(),name='mass-update'),
    path('restore-task/',RestoreTaskAPI.as_view(),name='restore-task'),
    path('restore-task/<str:ids>/',RestoreTaskAPI.as_view(),name='restore-task-by-ids'),
    path('metadata/',MetaDataAPI.as_view(),name='metadata'),
    # path('auth/me/permissions/',MePermissionsAPIView.as_view(),name='me-permissions'), 
    path(
    'role-permissions/',
    RolePermissionsAPIView.as_view(),
    name='role-permissions'
),  
    ]
        
    

    

    
    
    
    

    
    
    

    

    

    
    
    
 
    

    
    
   



    
    
    


    
    



   



























