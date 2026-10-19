"""QA owns orchestration, not tables: chat stores answers/citations and knowledge stores evidence.

The question-answer HTTP endpoint is in qa.views; no QA domain models are needed here.
"""

from django.db import models
