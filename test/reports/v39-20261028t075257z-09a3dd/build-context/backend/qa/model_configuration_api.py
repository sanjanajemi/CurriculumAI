"""Administrator-only model configuration; session/CSRF protection follows existing DRF policy."""
import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema_view
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdministrator
from chat.serializers import StrictInputSerializer
from config.schema import operation
from .model_selection import APPROVED_IDS, change_generation_model, configuration_response

logger = logging.getLogger(__name__)


class ModelUpdateSerializer(StrictInputSerializer):
    """A server-approved model plus explicit confirmation; clients cannot submit secrets."""
    tier_1_model_id = serializers.ChoiceField(choices=sorted(APPROVED_IDS))
    tier_2_model_id = serializers.ChoiceField(choices=sorted(APPROVED_IDS))
    confirm = serializers.BooleanField()

    def validate_confirm(self, value):
        if value is not True:
            raise serializers.ValidationError('Confirm the model change before saving.')
        return value


class ModelOptionSerializer(serializers.Serializer):
    id = serializers.CharField()
    display_name = serializers.CharField()
    tier_1 = serializers.BooleanField()
    tier_2 = serializers.BooleanField()


class ModelConfigurationSerializer(serializers.Serializer):
    tier_1_model_id = serializers.CharField(allow_null=True)
    tier_2_model_id = serializers.CharField(allow_null=True)
    configured = serializers.BooleanField()
    source = serializers.ChoiceField(choices=['database', 'environment'])
    tier_2_source = serializers.ChoiceField(choices=['database', 'environment'])
    updated_at = serializers.DateTimeField(allow_null=True)
    options = ModelOptionSerializer(many=True)


class ModelConfigurationUnavailable(APIException):
    status_code = 503
    default_detail = 'AI model configuration is temporarily unavailable. Please try again.'


@method_decorator(never_cache, name='dispatch')
@extend_schema_view(
    get=operation('AI Configuration', 'Read Tier 1 and Tier 2 generation models and approved options', 'administrator',
                  response=ModelConfigurationSerializer, errors=(403, 503)),
    patch=operation('AI Configuration', 'Change Tier 1 and Tier 2 generation models independently', 'administrator',
                    request=ModelUpdateSerializer, response=ModelConfigurationSerializer, write=True,
                    errors=(400, 403, 415, 503),
                    description='Requires confirm=true. Applies to subsequent requests; in-flight requests retain their captured model. Does not change embeddings or call OpenAI.'),
)
class ModelConfigurationView(APIView):
    permission_classes = [IsAdministrator]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]

    def handle_exception(self, exc):
        if not isinstance(exc, (APIException, DjangoPermissionDenied)):
            logger.warning('AI model configuration operation failed.')
            exc = ModelConfigurationUnavailable()
        return super().handle_exception(exc)

    def get(self, request):
        return Response(ModelConfigurationSerializer(configuration_response()).data)

    def patch(self, request):
        serializer = ModelUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = change_generation_model(request.user, serializer.validated_data['tier_1_model_id'],
                                         serializer.validated_data['tier_2_model_id'])
        return Response(ModelConfigurationSerializer(result).data)
