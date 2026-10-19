# CurriculumAI

CurriculumAI is a two-tier Retrieval-Augmented Generation (RAG) question-answering system designed for undergraduate Computer Programming students studying Scala.

The system retrieves evidence from approved course materials and generates course-grounded answers with traceable citations. When the available course evidence cannot support the complete question, CurriculumAI attempts a clearly labelled external AI answer.

The application combines a React/Vite frontend, Django REST Framework backend, PostgreSQL with pgvector, and OpenAI models for embeddings and answer generation.

- [Product Specification](PRODUCT.md)
- [API Documentation](backend/docs/OPENAPI.md)

---

## Key Features

- Course-grounded Tier 1 answers with validated citations
- Clearly labelled Tier 2 external AI fallback
- Separate handling of insufficient evidence, retrieval failure and an empty corpus
- Semantic retrieval using PostgreSQL and pgvector
- Bounded multi-turn conversation context
- Guest chat without permanent conversation storage
- Encrypted conversation history for registered students
- Email-based registration, login and password recovery
- Student and administrator account-management interfaces
- Administrator-only knowledge-source management
- PDF, PPTX, DOCX and website ingestion
- Maximum raw file upload size of 200 MB
- SHA-256 duplicate-file protection
- Sequential background ingestion
- Source deletion with a two-minute undo period
- Historical citation snapshots preserved after source deletion
- Privacy-preserving aggregate source-usage statistics
- Session authentication, CSRF protection and server-side permissions

---

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, Vite, React Router, React Markdown |
| Interface | Framer Motion, Lucide React |
| Backend | Python 3.13, Django, Django REST Framework |
| Database | PostgreSQL 17 with pgvector |
| AI | OpenAI embeddings and answer generation |
| Extraction | pypdf, python-pptx, python-docx, urllib3, Beautiful Soup |
| Security | Django sessions, CSRF protection, password hashing, Fernet encryption |
| API Documentation | drf-spectacular, Swagger UI |
| Testing | Django tests, Node.js tests, Playwright, axe |
| Local Deployment | Docker, Docker Compose |

Backend dependencies are defined in `backend/requirements.txt`.

Frontend dependencies are defined in `frontend/package.json` and `frontend/package-lock.json`.

---

## Project Structure

```text
CurriculumAI/
├── backend/
│   ├── accounts/       # Authentication and account management
│   ├── chat/           # Conversations, encryption and citations
│   ├── knowledge/      # Sources, uploads, extraction and ingestion
│   ├── qa/             # Retrieval, routing and answer generation
│   ├── config/         # Django settings and shared API infrastructure
│   ├── docs/           # API documentation
│   ├── manage.py
│   └── requirements.txt
├── frontend/
│   ├── src/            # React application
│   ├── public/
│   ├── tests/          # Unit and browser tests
│   ├── Dockerfile
│   ├── package.json
│   └── package-lock.json
├── docker/
│   └── postgres/
├── .env.example
├── .dockerignore
├── Dockerfile
├── compose.yaml
├── PRODUCT.md
└── README.md
```

Django migration files are retained as version-controlled database schema history.

---

## How Question Answering Works

When a student submits a question:

1. The backend receives the current question and bounded conversation context.
2. A query embedding is generated.
3. PostgreSQL/pgvector retrieves relevant chunks from successfully indexed course sources.
4. A Tier 1 model call assesses whether the retrieved evidence supports every substantive part of the question.
5. When evidence is sufficient, a course-grounded answer is generated.
6. The backend validates the structured response and citations before returning or storing the answer.
7. When course evidence is insufficient, CurriculumAI uses the clearly labelled Tier 2 external fallback.

The current retrieval configuration uses:

- Embedding model: `text-embedding-3-small`
- Vector dimensions: `1536`
- Retrieval: exact cosine ranking
- Default `top_k`: `5`
- Routing rule: `semantic-whole-question-v1`

`ROUTING_MIN_SIMILARITY` is retained for diagnostic purposes. It does not independently determine whether a question is answerable from course material.

### Tier 1: Course-Grounded Answer

Tier 1 may use only the retrieved course evidence.

The evidence must support every substantive part of the current question.

Citation validation checks that:

- citation markers refer to evidence supplied to the model;
- inline markers and structured citation entries agree;
- duplicate structured citation markers are rejected;
- quoted citation text is an exact contiguous substring of the evidence;
- citation metadata resolves to the corresponding source and chunk.

### Tier 2: External AI Answer

Tier 2 may use general model knowledge and does not present course citations.

Fallback reasons remain distinct:

| Reason | Meaning |
|---|---|
| `INSUFFICIENT_EVIDENCE` | Retrieval succeeded, but the course material did not support the complete question |
| `RETRIEVAL_FAILURE` | Course retrieval was technically unavailable |
| `EMPTY_CORPUS` | No usable indexed course material was available |

If external generation also fails, the backend returns a safe error rather than fabricating an answer.

---

## Knowledge Source Ingestion

Administrators can upload:

- PDF
- PPTX
- DOCX
- Website URLs

The raw file upload limit is:

```text
200 MB = 209715200 bytes
```

The limit is inclusive. Independent archive and parser security limits still apply.

The backend ingestion process performs:

1. File validation
2. File storage verification
3. Text extraction
4. Cleaning
5. Chunking
6. Metadata attachment
7. Embedding generation
8. Vector verification/indexing
9. Final verification

Supported source statuses include:

- `QUEUED`
- `PROCESSING`
- `INDEXED`
- `FAILED`
- `PENDING_DELETION`

Only successfully indexed sources with usable vectors participate in retrieval.

Ingestion continues independently after the file has been transferred to the backend.

Uploaded files are private and have no public media-serving route.

---

## Duplicate-File Protection

CurriculumAI calculates a streamed SHA-256 identity for supported uploaded files.

- Identical file contents are rejected even when the filename is different.
- Files with the same filename but different contents are allowed.
- Frontend hashing provides early duplicate-selection feedback.
- Backend validation and database constraints remain authoritative.
- Website sources are outside the binary-file duplicate rule.

---

## Accounts, Privacy and Encryption

CurriculumAI uses email-only Django session authentication.

Guest conversation history remains in browser memory and is not permanently stored.

Registered-student message content is encrypted before database storage using Fernet authenticated encryption.

Students can access only their own conversations.

Application administrators cannot inspect student conversation plaintext through administrator APIs.

Account-management functionality includes:

- email changes using current-password confirmation and verification of the new mailbox;
- authenticated password changes using the current password;
- email-based forgotten-password recovery;
- student account deletion with a two-minute undo period.

Password-reset credentials are submitted to the API in protected request bodies rather than API query strings.

---

## Source Deletion

Requesting source deletion immediately removes the source from future retrieval and begins a two-minute undo period.

After the undo period expires, the deletion worker removes:

- the source;
- uploaded file;
- chunks;
- embeddings.

Historical citation snapshots remain so previously generated answers can continue to show source information.

Administrator source-usage statistics expose aggregate usage information without exposing student conversation content.

---

## Running with Docker

### Prerequisites

Install:

- Docker Desktop or compatible Docker Engine
- Docker Compose v2
- Git

### Clone the Project

```powershell
git clone https://github.com/sanjanajemi/CurriculumAI.git
Set-Location CurriculumAI
```

### Create Local Configuration

If `.env` does not already exist:

```powershell
Copy-Item .env.example .env
```

Configure the required local values.

Never commit `.env`.

Important backend configuration includes:

- `DJANGO_SECRET_KEY`
- `CHAT_ENCRYPTION_KEY`
- database configuration
- `OPENAI_API_KEY`
- `OPENAI_CHAT_MODEL`
- `EMBEDDING_MODEL`

Do not place backend secrets in frontend `VITE_*` variables.

### Build and Start

```powershell
docker compose config --quiet
docker compose build
docker compose up -d
docker compose ps -a
```

Expected services include:

| Service | Purpose |
|---|---|
| `db` | PostgreSQL with pgvector |
| `migrate` | Applies Django migrations |
| `backend` | Django REST API |
| `frontend` | React frontend |
| `ingestion-worker` | Sequential source ingestion |
| `deletion-worker` | Pending source/account deletion |

### Application URLs

- Frontend: <http://localhost:5173>
- API schema: <http://127.0.0.1:8000/api/schema/>
- Swagger UI: <http://127.0.0.1:8000/api/docs/>

### Create an Administrator

```powershell
docker compose exec backend python manage.py createsuperuser
```

Sign in through the CurriculumAI frontend and open:

```text
http://localhost:5173/admin
```

The built-in Django `/admin/` web interface is disabled. `createsuperuser` remains available for creating application administrator accounts.

---

## Development

### Frontend

Stop the Docker frontend before running Vite locally:

```powershell
docker compose stop frontend
Set-Location frontend
npm ci
npm run dev
```

Open:

```text
http://localhost:5173
```

To restore the Docker frontend:

```powershell
Set-Location ..
docker compose up -d frontend
```

### Django Checks

Run:

```powershell
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
```

These commands provide system and migration consistency checks without creating new migrations.

---

## Testing

### Frontend

From `frontend`:

```powershell
npm ci
npm test
npm run lint
npm run build
npm run test:e2e
```

Browser tests use synthetic application APIs and mocked AI responses.

### Backend

Backend tests should use a dedicated PostgreSQL test environment rather than the application database.

Run the standard Django test suite using the configured isolated test database:

```powershell
python manage.py test
```

The automated test suite covers areas including:

- authentication and authorization;
- CSRF protection;
- registration and password recovery;
- account management;
- encrypted conversation storage;
- conversation ownership;
- upload validation;
- duplicate-file detection;
- website SSRF protection;
- ingestion;
- retrieval;
- hybrid RAG routing;
- citation validation;
- source deletion and undo;
- administrator privacy boundaries.

Provider-dependent automated tests use mocks rather than live OpenAI calls.

---

## API Documentation

Detailed REST API documentation is available in:

- [backend/docs/OPENAPI.md](backend/docs/OPENAPI.md)

When the backend is running:

- Swagger UI: <http://127.0.0.1:8000/api/docs/>
- OpenAPI schema: <http://127.0.0.1:8000/api/schema/>

Authentication uses Django session cookies rather than JWT.

---

## Security and Deployment Scope

Implemented controls include:

- Django password hashing
- Email-only identity
- Session authentication
- CSRF protection
- Owner-only conversation access
- Administrator/student permission separation
- Encrypted registered-user message content
- Private uploaded-file storage
- Streamed upload-size enforcement
- SHA-256 file identity hashing
- File-signature and Office-package validation
- Website SSRF and redirect protection
- Restricted Markdown rendering
- Safe API error responses
- Backend validation of model output and citations
- Disabled built-in Django administrator login

The included Docker configuration is intended for local academic use.

A public production deployment would require additional deployment-specific hardening, including:

- HTTPS
- Secure cookies
- Production application/static servers
- Shared cache-backed throttling
- Supervised workers
- Monitoring
- Verified backups
- Least-privilege database configuration

Never commit `.env`, publish private credentials or expose encryption keys in frontend assets.

---

## Project Documentation

- [PRODUCT.md](PRODUCT.md) — detailed product specification and behaviour
- [backend/docs/OPENAPI.md](backend/docs/OPENAPI.md) — REST API contracts
- Swagger UI — interactive API documentation while the backend is running

---

## Project Status

CurriculumAI is an academic Final Year Project developed as part of the **BSc (Hons) Computer Science** programme at **De Montfort University**.

The system is intended for research and controlled educational evaluation.

The model identifiers, retrieval configuration and evaluation corpus should remain stable during formal system evaluation.

---

## Author

**Sanjana Akter Jemi**  
BSc (Hons) Computer Science  
De Montfort University  
Final Year Project, 2026–2027  

GitHub: [sanjanajemi](https://github.com/sanjanajemi)

---

## Disclaimer

CurriculumAI is an educational research prototype.

AI-generated responses may contain errors. Grounding, citation validation and fallback labelling improve transparency but do not guarantee that every generated statement is correct.

Students should verify important academic information against authoritative course materials and instructor guidance.