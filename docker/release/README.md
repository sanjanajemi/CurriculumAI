# CurriculumAI examiner deployment

Download this directory as a small package after the release is published. Keep
`compose.release.yaml`, `.env.example`, `setup.ps1` and `init-vector.sql` together.
Only Docker Desktop with Linux containers and Docker Compose v2 are required.
The release targets Linux AMD64. ARM hosts require compatible emulation and have
not been verified. Allow at least 6 GB free disk space for images and initial
data, with additional space for uploaded documents and database growth.

## First start

Open PowerShell in this directory. Run `./setup.ps1` to pull the backend image and
generate a new private `.env` with independent Django, encryption and database
secrets. If PowerShell blocks scripts, use the manual alternative below or a
process-scoped execution policy permitted by your organisation.

Edit `.env` privately. Supply `OPENAI_API_KEY` and a supported Responses API
model ID in `OPENAI_CHAT_MODEL` for AI use. The administrator interface can later
override Tier 1 and Tier 2 models independently. OpenAI account access and billing
are required for generation and new embeddings. Never put keys in `VITE_*`.

```powershell
docker compose -f compose.release.yaml pull
docker compose -f compose.release.yaml config --quiet
docker compose -f compose.release.yaml up -d --wait --wait-timeout 180
docker compose -f compose.release.yaml ps -a
docker compose -f compose.release.yaml exec backend python manage.py createsuperuser
```

Enter your own administrator email and password interactively. Open
http://localhost:5173 and sign in at http://localhost:5173/admin.
Swagger is at http://localhost:8000/api/docs/.
This is the existing local academic HTTP runtime, using Django runserver and Vite
preview. Ports bind only to the marker's computer. Keep `DJANGO_DEBUG=True` and
the supplied HTTP cookie settings for this local mode. Internet deployment needs
a separate HTTPS deployment design.

The default mail backend writes verification/reset emails to local backend logs.
It sends no real emails. To complete registration or recovery, inspect the private
local logs with `docker compose -f compose.release.yaml logs backend`; never share
these logs because they contain verification secrets. Real email delivery requires
private SMTP configuration using the EMAIL_* variables in `.env.example`.
Reset links use `PASSWORD_RESET_CONFIRM_URL`, which must match the frontend URL.

## Knowledge base

A new installation has no course sources, private conversations or user records.
pgvector is created by `init-vector.sql` on the new database volume and the
`migrate` service applies the schema before workers or API startup.

Obtain the approved, fixed Scala corpus privately from the project owner. Upload
the permitted PDF, PPTX or DOCX files through administrator Knowledge Sources.
The ingestion worker extracts, chunks, embeds and verifies them. Wait for every
required source to become INDEXED before assessing course-grounded answers.
Verify the agreed file/source manifest against the research corpus. Do not
substitute unrelated demonstration documents for the fixed evaluation corpus.
Individual website URLs can also be registered when approved for use.

New ingestion incurs OpenAI embedding charges. A fresh empty corpus can provide
labelled Tier 2 assistance when API credentials/models are configured, but cannot
provide a course-grounded Tier 1 answer until indexing succeeds.
Private course documents and existing application data are excluded from the
public images. Permission to distribute the course corpus must be confirmed by
the project owner. This package intentionally uses clean ingestion rather than
automatically exporting student accounts, chat history or research records.

## Stop and restart

```powershell
docker compose -f compose.release.yaml stop
docker compose -f compose.release.yaml up -d --wait --wait-timeout 180
```

Named volumes retain database rows, vectors and private documents. Keep the same
project name and `.env` on restart. Back up the encryption key securely; replacing
it makes existing encrypted titles/messages unreadable. Changing a database
password in `.env` does not change the password inside an existing database.
Do not use `down -v` or delete the volumes when preserving data.

## Troubleshooting

- `pull access denied` or `manifest unknown` means the tag is unpublished or access
  is restricted. Confirm publication and use `docker login` for private images.
- Configuration errors naming a variable mean `.env` needs the corresponding
  nonblank setting. `config --quiet` avoids displaying resolved secrets.
- Database migration errors mentioning vector require the supplied SQL file and
  a database with the vector extension. Initialization SQL runs only for new
  volumes. Never reset an existing database to resolve this without a backup.
- If ports are busy, stop the conflicting application or set `FRONTEND_PORT` and
  `BACKEND_PORT` in `.env`. For a different frontend port, also update
  `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` and
  `PASSWORD_RESET_CONFIRM_URL` consistently.
- Check service health with `ps -a`. Check private local logs with `logs --tail 50`.
  A successful `migrate` container exits with code 0 by design.
- AI errors require a valid key, available structured-output model, account quota
  and internet access. Source failures are visible in administrator source details.
- Database and media volumes belong to the Compose project. They are separate
  from images downloaded from Docker Hub.

## Manual environment setup

Copy `.env.example` to `.env` and generate secrets with Docker only:

```powershell
docker run --rm --network none --entrypoint python sanjanajemi/curriculumai-backend:demo-2026.11.07-1 -c "import secrets; from cryptography.fernet import Fernet; print(secrets.token_urlsafe(64)); print(Fernet.generate_key().decode()); print(secrets.token_urlsafe(32))"
```

Store the three lines privately as `DJANGO_SECRET_KEY`, `CHAT_ENCRYPTION_KEY` and
`DB_PASSWORD`, respectively. They are secrets; do not screenshot or share the output.
Use a private editor for credentials and keep `.env` outside Git and public archives.

## Verification status

See `VERIFICATION.md` for executed checks and publication status. Local image
verification and a Docker Hub pull verification are distinct release gates.
