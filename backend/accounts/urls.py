"""HTTP route table for accounts.

Paths dispatch to thin permission-checked views; business operations live in services.
"""

from django.urls import path

from .account_views import (
    AdminPasswordView, AdminProfileView, AdminStudentListView, DeleteAccountView,
    PasswordResetConfirmView, PasswordResetRequestView,
)

from .views import (
    CompleteRegistrationView, CsrfView, LoginView, LogoutView, MeView,
    RequestRegistrationCodeView, VerifyRegistrationCodeView,
)

app_name = 'accounts'

urlpatterns = [
    path('csrf/', CsrfView.as_view(), name='csrf'),
    path('login/', LoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('me/', MeView.as_view(), name='me'),
    path('register/request-code/', RequestRegistrationCodeView.as_view(), name='register-request-code'),
    path('register/verify-code/', VerifyRegistrationCodeView.as_view(), name='register-verify-code'),
    path('register/complete/', CompleteRegistrationView.as_view(), name='register-complete'),
    path('password-reset/request/', PasswordResetRequestView.as_view(), name='password-reset-request'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password-reset-confirm'),
    path('account/', DeleteAccountView.as_view(), name='account'),
    path('admin/profile/', AdminProfileView.as_view(), name='admin-profile'),
    path('admin/password/', AdminPasswordView.as_view(), name='admin-password'),
    path('admin/users/', AdminStudentListView.as_view(), name='admin-users'),
]
