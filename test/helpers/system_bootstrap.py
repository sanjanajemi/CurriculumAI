"""Create only synthetic accounts/documents in the runner's disposable system database."""
import os
from pathlib import Path
from django.contrib.auth import get_user_model
from django.db import connection
from knowledge.models import KnowledgeSource
from chat.models import Conversation
from test.thesis_verification.shared.knowledge.test_extraction import pdf_bytes

if os.environ.get('VERIFY39_LIVE') != 'approved' or connection.settings_dict['NAME'] != 'verify39_system':
    raise RuntimeError('Refusing bootstrap outside the approved isolated system database.')
User = get_user_model()
if User.objects.exists() or KnowledgeSource.objects.exists() or Conversation.objects.exists():
    raise RuntimeError('System bootstrap requires a new empty database; never reset existing records.')
User.objects.create_user('admin39@example.invalid', os.environ['VERIFY39_SYSTEM_PASSWORD'], is_staff=True)
User.objects.create_user('student39@example.invalid', os.environ['VERIFY39_SYSTEM_PASSWORD'])
destination = Path(os.environ['VERIFY39_RESULTS']) / 'system-fixtures'
destination.mkdir(exist_ok=True)
(destination / 'recursion39.pdf').write_bytes(pdf_bytes([
    'In Scala, recursion occurs when a function calls itself. A base case stops recursion. '
    'A recursive case calls the function with a smaller input.']))
(destination / 'parameters39.pdf').write_bytes(pdf_bytes([
    'In Scala, recursion occurs when a function calls itself. A base case stops recursion. '
    'A recursive case calls the function with a smaller input. '
    'A Scala function can have multiple parameter lists. For example, '
    'def add(a: Int)(b: Int): Int = a + b. Invoke it as add(2)(3), which returns 5.']))
print('Synthetic system fixtures created; no provider request made.')
