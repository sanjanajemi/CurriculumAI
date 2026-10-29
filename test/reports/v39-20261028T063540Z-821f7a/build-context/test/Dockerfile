FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/workspace:/app
WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --home-dir /app app \
    && mkdir /app/media && chown app:app /app/media
COPY backend/ /app/
COPY test/ /workspace/test/
USER 10001:10001
CMD ["python", "manage.py", "test", "test.unit_test", "test.integration_test", "test.functional_test", "test.edge_case_test", "--settings=test.helpers.settings", "--noinput", "--verbosity=2"]
