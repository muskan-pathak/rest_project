# Project Management API
A backend REST API for managing projects, clients, team members and tasks, built with Django and Django REST Framework. Every user has a profile (role), and what they can see or do depends on that profile.
** Contents
- Features
- Tech stack
- Project structure
- Database design
- Roles and permissions
- Authentication and OTP flow
- API endpoints
- Setup
- Notes

** Features

- **Authentication:** login with email and password, JWT access and refresh tokens
- **OTP:** email OTP for verification and password reset, valid for 5 minutes, max 3 requests per 12 hours
- **Users:** create and manage users, each linked to a profile (role)
- **Clients:** create and manage clients
- **Projects:** projects with type, status, manager, client and multiple file attachments
- **Project mapping:** a manager assigns team leaders to a project, and they get an email
- **Tasks:** tasks inside a project, assigned to developers, with deadline and status
- **Task comments:** comments on tasks by the people involved
- **Soft delete:** users, clients, projects and tasks are marked as deleted instead of being removed, and can be restored
- **Search and filters:** search, filters and pagination on the list APIs

** Tech stack

- **Python** - backend code
- **Django** - models, ORM, email
- **Django REST Framework** - serializers, views, pagination
- **djangorestframework-simplejwt** - JWT login
- **Pillow** - user profile image
- **Django SMTP mail** - OTP and project assignment emails

** Project structure

- `models.py` - all database tables
- `serializers.py` - validation rules and response format
- `views.py` - API views and permission logic
- `urls.py` - all the routes
- `utils.py` - OTP helpers, unique username generator, team leader email
- `signals.py` - deletes the file from storage when a project attachment is deleted
- `tests.py` - empty for now

** Database design

- **User** - extends Django's `AbstractUser`, with personal details, status and OTP fields. Linked to Profile
- **Profile** - the role of a user
- **Client** - client details and status
- **Project** - title, dates, description and manager. Linked to Client or client user, ProjectType and ProjectStatus
- **ProjectType, ProjectStatus, TaskStatus** - lookup tables
- **ProjectAttachment** - files uploaded for a project
- **ProjectMapping** - team leaders assigned to a project
- **ProjectTask** - a task with assign by, assign to, deadline and status. Linked to Project, User and TaskStatus
- **TaskComment** - a comment on a task, linked to the task and the user who wrote it

User, Client, Project, ProjectMapping and ProjectTask all inherit from a `BaseModel`, which stores `created_by`, `created_at`, `modified_by` and `modified_at`.

A project belongs to either a `Client` or a `client_user` (a user with the Client profile), but never both.

** Roles and permissions

Default profiles: Super Admin, Admin, Manager, Team Leader, Developer, Human Resource, Client.

**Super Admin**
- Can do everything
- Sees all projects, tasks and comments
- Can delete any task or comment

**Admin**
- Can create users and projects
- Can update and delete any project
- Can update any task
- Sees everything except what a Super Admin created
- Cannot delete tasks or comments created by a Super Admin

**Manager**
- Sees only the projects assigned to them
- Can update only their own project, and only the description, status and new attachments
- Cannot delete old attachments
- Is the only role that can create a project mapping, and only for their own project
- Can create tasks, and update or delete only the tasks they created
- Can comment on tasks assigned by them or to them

**Team Leader**
- Sees projects they created or manage, and projects they are mapped to
- Can create tasks only in projects they are mapped to
- Can update or delete only the tasks they created
- Can comment on tasks assigned by them or to them

**Developer**
- Can be assigned tasks
- Can comment on tasks assigned to them

**Client**
- Sees only their own projects

**Everyone**
- Can create clients, but can only edit or delete the clients they created (Admin and Super Admin can edit all)
- Can edit and delete only their own comments

Some more rules:
- Only Admin and Super Admin can change a user's profile, email, username or status.
- Tasks can only be assigned to active Developers, and only Super Admin, Admin, Manager or Team Leader can assign them.
- A task title must be unique inside a project.
- Only active Team Leaders can be added to a project mapping.

## Authentication and OTP flow
All APIs except the auth ones need a token in the header:

```
Authorization: Bearer <access_token>
```

Forgot password flow:

1. The user sends their email to `/auth/forgot-password/`
2. The API checks the request limit (3 per 12 hours)
3. A 6 digit OTP is generated, its hash is saved in the database and the OTP is emailed (valid for 5 minutes)
4. The user sends the email, OTP and new password to `/auth/reset-password/`
5. The API checks the OTP and its expiry, then saves the new password

The OTP is never stored as plain text, only its hash is saved in the database.

## API endpoints

### Auth

- `POST /auth/login/` - login, returns access and refresh token
- `POST /auth/send-otp/` - send OTP to email
- `POST /auth/verify-otp/` - verify the OTP
- `POST /auth/forgot-password/` - send password reset OTP
- `POST /auth/reset-password/` - reset password using OTP

### Users and profiles

- `GET, POST /users/` - list users, create user
- `GET, PUT, PATCH /users/<id>/` - view or update a user
- `PATCH /users/<id>/` with an empty body - soft delete a user
- `PATCH /users/restore/` or `/users/restore/<ids>/` - restore users
- `GET, POST /profiles/` - list profiles, create profile
- `GET, PUT, PATCH, DELETE /profiles/<id>/` - manage a profile
- `GET /profiles/<id>/users/` - users under a profile
- `GET /profiles/by-name/<name>/users/` - users under a profile name

### Clients

- `GET, POST /clients/` - list clients, create client
- `GET, PUT, PATCH /clients/<id>/` - view or update a client
- `PATCH /clients/<id>/` with an empty body - soft delete a client
- `PATCH /clients/restore/` or `/clients/restore/<ids>/` - restore clients

### Projects

- `GET, POST /projects/` - list projects, create project
- `GET, PUT, PATCH /projects/<id>/` - view or update a project
- `PATCH /projects/<id>/` with an empty body, or `DELETE /projects/<id>/` - soft delete a project
- `DELETE /projects/<id>/attachments/<attachment_id>/` - delete one attachment
- `PATCH /projects/restore/` or `/projects/restore/<ids>/` - restore projects
- `GET, POST /project-types/` - project types
- `GET, PUT, PATCH, DELETE /project-types/<id>/` - manage a project type
- `GET, POST /project-statuses/` - project statuses
- `GET, PUT, PATCH, DELETE /project-statuses/<id>/` - manage a project status
- `GET, POST /project-mapping/` - list mappings, create mapping
- `GET, PUT, PATCH /project-mapping/<id>/` - view or update a mapping
- `PATCH /project-mapping/<id>/` with an empty body - delete a mapping

### Tasks and comments

- `GET, POST /project-tasks/` - list tasks, create task
- `GET, PUT, PATCH /project-tasks/<id>/` - view or update a task
- `PATCH /project-tasks/<id>/` with an empty body - soft delete a task
- `GET, POST /task-statuses/` - task statuses
- `GET, PUT, PATCH, DELETE /task-statuses/<id>/` - manage a task status
- `GET, POST /task-comments/` - list comments, add comment
- `GET, PUT, PATCH, DELETE /task-comments/<id>/` - manage a comment

### Query parameters

The list APIs for users, clients and projects support:

- `search` (for example `?search=john`) - searches across the main fields
- `first_name`, `last_name`, `email` (for example `?email=gmail`) - filter on that field
- `status` (for example `?status=inactive`) - on projects, shows the deleted ones
- `page` (for example `?page=2`) - pagination

## Setup

1. Clone the repo and create a virtual environment

```
python -m venv venv
venv\Scripts\activate        # on Linux/Mac: source venv/bin/activate
```

2. Install the packages

```
pip install django djangorestframework djangorestframework-simplejwt pillow
```

3. Check these in `settings.py`

   - `AUTH_USER_MODEL` points to the `User` model of this app
   - `rest_framework` and `rest_framework_simplejwt` are in `INSTALLED_APPS`
   - `MEDIA_URL` and `MEDIA_ROOT` are set (needed for images and attachments)
   - Email settings: `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`
   - `PAGE_SIZE` is set inside `REST_FRAMEWORK`

4. Import `signals` inside the `ready()` method of the app's `apps.py`, otherwise attachment files will not be deleted from storage.

5. Run migrations and start the server

```
python manage.py makemigrations
python manage.py migrate
python manage.py runserver
```

6. Create the default profiles and at least one Super Admin user, because most APIs need a logged in user.
** Notes
- When a user is created, the username is made from the part of the email before `@`, and the starting password is that same part followed by `@123`. The user should change it after the first login.
- Soft delete is done with a `PATCH` request that has an empty body. The record stays in the database and can be restored later.
- Project attachments are real files, so they are removed from storage when the attachment is deleted.
- Team leaders get an email with the project details as soon as a mapping is created.

