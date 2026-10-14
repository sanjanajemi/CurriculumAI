"""HTTP route table for accounts.

Paths dispatch to thin permission-checked views; business operations live in services.
"""

from django.urls import path

from .account_views import (
    AdminPasswordView, AdminProfileView, AdminStudentListView, DeleteAccountView,
    PasswordResetConfirmView, PasswordResetRequestView, PasswordResetValidateView,
    StudentPasswordCodeView, StudentPasswordView, UndoAccountDeletionView,
)

from .views import (
    CompleteRegistrationView, CsrfView, LoginView, LogoutView, MeView,
    RequestRegistrationCodeView, VerifyRegistrationCodeView,
)
from .admin_views import AdminEmailConfirmPasswordView, AdminEmailRequestCodeView, AdminEmailVerifyView
from .student_views import StudentEmailConfirmPasswordView, StudentEmailRequestCodeView, StudentEmailVerifyView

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
    path('password-reset/validate/', PasswordResetValidateView.as_view(), name='password-reset-validate'),
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password-reset-confirm'),
    path('account/', DeleteAccountView.as_view(), name='account'),
    path('account/undo-delete/', UndoAccountDeletionView.as_view(), name='account-undo-delete'),
    path('account/password/request-code/', StudentPasswordCodeView.as_view(), name='account-password-code'),
    path('account/password/', StudentPasswordView.as_view(), name='account-password'),
    path('account/email/confirm-password/', StudentEmailConfirmPasswordView.as_view(), name='account-email-confirm-password'),
    path('account/email/request-code/', StudentEmailRequestCodeView.as_view(), name='account-email-request-code'),
    path('account/email/verify/', StudentEmailVerifyView.as_view(), name='account-email-verify'),
    path('admin/profile/', AdminProfileView.as_view(), name='admin-profile'),
    path('admin/password/', AdminPasswordView.as_view(), name='admin-password'),
    path('admin/email/confirm-password/', AdminEmailConfirmPasswordView.as_view(), name='admin-email-confirm-password'),
    path('admin/email/request-code/', AdminEmailRequestCodeView.as_view(), name='admin-email-request-code'),
    path('admin/email/verify/', AdminEmailVerifyView.as_view(), name='admin-email-verify'),
    path('admin/users/', AdminStudentListView.as_view(), name='admin-users'),
]
