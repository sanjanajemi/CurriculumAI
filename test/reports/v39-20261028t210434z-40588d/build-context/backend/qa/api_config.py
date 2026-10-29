"""Central HTTP request limits for the QA adapter, separate from RAG tuning settings."""

# Bound JSON parsing as well as the smaller context window sent to the provider.
MAX_ANSWER_REQUEST_BYTES = 128 * 1024
GUEST_ANSWER_RATE = '10/min'
STUDENT_ANSWER_RATE = '20/min'
