"""
URL configuration for user_model project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
# from django.contrib import admin
# from django.conf import settings
# from django.conf.urls.static import static
# from django.urls import path,include,re_path
# from django.http import JsonResponse

# def invalid_url(request, path=None):
#     return JsonResponse(
#         {
#             "error": "Invalid URL. Please provide a valid API endpoint."
#         },
#         status=404
#     )

# urlpatterns = [
#     path('admin/', admin.site.urls),
#     path('api/', include('users.urls')),
#     re_path(r'^(?P<path>.*)$', invalid_url),]

# if settings.DEBUG:
#     urlpatterns += static(
#         settings.MEDIA_URL,
#         document_root=settings.MEDIA_ROOT
#     )

from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import path, include, re_path
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

@csrf_exempt
def invalid_url(request, path=None):
    return JsonResponse(
        {
            "error": "Invalid URL. Please provide a valid API endpoint."
        },
        status=404
    )

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('users.urls')),
]

if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )
# Invalid URL handler
urlpatterns.append(
    re_path(r'^(?P<path>.*)$', invalid_url)
)

    
    














