"""Public API metadata and same-origin Swagger transport; no application secrets or data.

Local sidecar assets avoid CDN dependencies. Swagger uses browser-managed session
cookies; its interceptor obtains CSRF tokens without persisting credentials.
"""

SPECTACULAR_SETTINGS = {
    'TITLE': 'CurriculumAI API',
    'DESCRIPTION': (
        'Backend API for CurriculumAI, a two-tier retrieval-augmented question-answering system '
        'for Computer Programming students.\n\n'
        '**Authentication:** Django sessions and CSRF, not JWT. Public endpoints require no '
        'login; state-changing public requests still require CSRF. Student endpoints require '
        'an active non-administrator account and owner-only conversation access. Administrator '
        'endpoints require active staff. Administrators cannot use student QA/history.\n\n'
        '**Swagger workflow:** Execute login with your own credentials, or complete verified '
        'registration. The browser retains the HttpOnly session cookie. Swagger automatically '
        'fetches a fresh token from `/api/auth/csrf/` before mutations, including after login '
        'rotates CSRF. Leave the CSRF header placeholder unchanged. Do not paste session cookies '
        'into Authorize; cookie authentication is browser-managed. Log out when finished.\n\n'
        '**Other clients:** Retain cookies, obtain `csrfToken` from `/api/auth/csrf/`, and send '
        '`X-CSRFToken` on POST/PATCH/DELETE. Login/registration return a new token. '
        'Examples are synthetic. Try it out makes real requests: uploads, deletion, email and '
        'QA can change state or use provider credit. Documentation generation never calls AI '
        'or reads conversation/source records. Errors retain existing safe response formats.'
    ),
    'VERSION': '1.0.0',
    'SERVE_PERMISSIONS': ['rest_framework.permissions.AllowAny'],
    'SERVE_AUTHENTICATION': [],
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    # Stable names distinguish single-tier responses from stored message tiers.
    'ENUM_NAME_OVERRIDES': {
        'MessageTierEnum': ['TIER_1', 'TIER_2'],
        'Tier1Enum': ['TIER_1'],
        'Tier2Enum': ['TIER_2'],
        'FallbackReasonEnum': ['INSUFFICIENT_EVIDENCE', 'RETRIEVAL_FAILURE', 'EMPTY_CORPUS',
                               'CITATION_VALIDATION_FAILURE', 'RESPONSE_VALIDATION_FAILURE', 'SOURCE_VERIFICATION_FAILURE'],
        'SourceTypeEnum': 'knowledge.api_schema.SOURCE_TYPES',
        'SourceStatusEnum': 'knowledge.api_schema.SOURCE_STATUSES',
        'ProcessingStageEnum': 'knowledge.api_schema.PROCESSING_STAGES',
        'GenerationModelEnum': 'qa.model_selection.APPROVED_CHOICES',
        'GenerationModelSourceEnum': ['database', 'environment'],
    },
    'SWAGGER_UI_DIST': 'SIDECAR',
    'SWAGGER_UI_FAVICON_HREF': 'SIDECAR',
    'POSTPROCESSING_HOOKS': [
        'drf_spectacular.hooks.postprocess_schema_enums',
        'config.schema.finalize_schema',
    ],
    'SWAGGER_UI_SETTINGS': """{
      deepLinking: true,
      persistAuthorization: false,
      validatorUrl: null,
      requestInterceptor: async function(request) {
        const target = new URL(request.url, window.location.href);
        if (target.origin !== window.location.origin) {
          throw new Error('Swagger requests must stay on the backend origin.');
        }
        request.credentials = 'same-origin';
        if (!['GET', 'HEAD', 'OPTIONS'].includes((request.method || 'GET').toUpperCase())) {
          const response = await fetch('/api/auth/csrf/', {
            credentials: 'same-origin', cache: 'no-store'
          });
          if (!response.ok) throw new Error('CSRF token unavailable; retry shortly.');
          const body = await response.json();
          if (typeof body.csrfToken !== 'string') throw new Error('CSRF token unavailable.');
          request.headers['X-CSRFToken'] = body.csrfToken;
        }
        return request;
      }
    }""",
    'TAGS': [
        {'name': 'Authentication', 'description': 'Public login, session identity and logout.'},
        {'name': 'Registration', 'description': 'Email code, verification and automatic session login.'},
        {'name': 'Accounts', 'description': 'Password reset and own-account management.'},
        {'name': 'Administration', 'description': 'Administrator profile/password and private aggregate user status.'},
        {'name': 'Conversations', 'description': 'Student-owner encrypted conversation storage and history.'},
        {'name': 'Question answering', 'description': 'Guest/student multi-turn RAG and distinct fallback outcomes.'},
        {'name': 'Knowledge sources', 'description': 'Administrator uploads, lifecycle and aggregate statistics.'},
    ],
}
