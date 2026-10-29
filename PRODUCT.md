# CurriculumAI — Product Specification

**Document:** `PRODUCT.md`  
**Version:** MVP Draft 0.2  
**Date:** 2026-10-06  
**Product:** CurriculumAI  
**Status:** Active product specification for MVP development

---

## 1. Product Overview

CurriculumAI is a two-tier Retrieval-Augmented Generation (RAG) question-answering application for undergraduate Computer Programming students studying Scala.

The product provides a conversational student interface for asking conceptual Scala questions. CurriculumAI first attempts to retrieve relevant evidence from an administrator-managed course knowledge corpus. When sufficient course evidence is available, it generates a course-grounded Tier 1 response with source citations. When sufficient course evidence is not identified, it falls back to an external OpenAI-generated Tier 2 response that is clearly labelled as not course-grounded.

CurriculumAI also provides a protected administrator interface for managing the course knowledge corpus and viewing limited account-level system information without exposing student conversation content.

---

## 2. MVP Goal

The MVP must deliver a complete running application that demonstrates the full core workflow:

1. An administrator uploads approved course material.
2. CurriculumAI automatically prepares each uploaded source for retrieval.
3. A student can ask a conceptual Scala question as either a guest or authenticated user.
4. CurriculumAI retrieves relevant course evidence from all successfully indexed sources.
5. CurriculumAI generates either a Tier 1 course-grounded response with citations or a clearly labelled Tier 2 OpenAI response.
6. Authenticated students automatically receive persistent, encrypted conversation history.
7. Administrators can manage knowledge sources and see whether ingestion succeeded or failed.

The MVP prioritises the working RAG pipeline, transparent response origin, robust ingestion, privacy-conscious conversation storage, and a usable student experience.

---

## 3. Technology Stack

### Frontend
- React
- Vite
- Plain CSS initially

### Backend
- Django
- Django REST Framework

### Database and Retrieval
- PostgreSQL
- pgvector

### External AI
- OpenAI API

### Source Processing
- PowerPoint (`.pptx`) ingestion
- PDF (`.pdf`) ingestion
- Word document (`.docx`) ingestion
- Website URL ingestion
- Exact parsing and webpage-extraction libraries may be selected during implementation

### Secrets and Configuration
- Environment variables stored outside source control
- OpenAI API keys, encryption keys, email credentials, and database credentials must never be exposed in the React frontend or committed to Git

---

## 4. User Roles

### 4.1 Guest Student

A guest student may:
- open CurriculumAI without logging in;
- start a new chat;
- ask conceptual Scala questions;
- use multi-turn conversation within the current session;
- receive Tier 1 or Tier 2 responses;
- view Tier 1 citations;
- see clear Tier labels and fallback messages.

Guest conversation history is not permanently stored as account history.

### 4.2 Registered Student

A registered student may do everything a guest can do and may additionally:
- register using email verification;
- log in and log out;
- use forgot-password functionality;
- have conversations saved automatically;
- view and reopen previous conversations;
- use multi-turn conversational context;
- receive automatically generated chat titles;
- rename their own chats;
- delete their own chats;
- delete their own account.

### 4.3 Administrator

An administrator may:
- log in to the protected administrator area;
- change their own email address;
- change their own phone number;
- change their own password;
- upload one or multiple knowledge-source files;
- view the knowledge-source queue and ingestion progress;
- view successfully indexed, queued, processing, failed, and pending-deletion sources;
- retry an individual failed source;
- delete a knowledge source using the defined delayed hard-delete process;
- view aggregate source-usage information;
- view registered users by email and Active/Inactive status.

The administrator must not be able to delete the administrator account through the application.

The administrator must not be able to read or delete individual student conversations through the MVP administrator interface.

---

## 5. Student Interface

### 5.1 General Layout

The student interface should use a familiar chat-style interaction pattern without copying ChatGPT branding or proprietary visual assets.

The main layout contains:
- a left sidebar;
- a central conversation area;
- a question composer at the bottom.

### 5.2 Left Sidebar

For authenticated students, the sidebar contains:
- CurriculumAI branding;
- **New Chat**;
- conversation history;
- automatically generated chat titles;
- rename/delete actions for owned chats;
- account access;
- logout.

For guests, the sidebar contains:
- CurriculumAI branding;
- **New Chat**;
- current-session chat state where appropriate;
- Log in;
- Create account.

### 5.3 New Chat

Selecting **New Chat** starts a new conversation context.

A new conversation initially uses the title:

`New chat`

After the first student question, CurriculumAI automatically creates a concise title based on that question.

The MVP should use deterministic title generation rather than an additional AI request. The title may be derived from the first meaningful words of the first question and limited to a sensible display length.

Authenticated students may manually rename their own conversation title.

Conversation titles stored for authenticated users must be protected in the same privacy model as stored conversation history.

### 5.4 Question Composer

The composer must:
- accept multiline questions;
- use a placeholder such as `Ask a conceptual Scala question...`;
- submit with Enter;
- insert a new line with Shift+Enter;
- reject empty or whitespace-only questions;
- disable duplicate submission while a request is being processed;
- provide clear loading feedback;
- be keyboard accessible.

### 5.5 Multi-turn Conversation

CurriculumAI must support follow-up questions that depend on earlier turns in the same conversation.

Example:

- Student: `What is pattern matching in Scala?`
- CurriculumAI: responds.
- Student: `Can you explain that more simply?`

CurriculumAI should understand that `that` refers to the previous discussion.

Conversation context must be scoped to the current conversation and must not leak across different users or chats.

### 5.6 Loading and Errors

While a question is being processed, the student must see clear feedback such as:

`Searching course material and preparing an answer...`

Raw server exceptions, stack traces, API keys, database errors, or provider errors must never be shown to students.

---

## 6. Student Registration and Authentication

### 6.1 Identity

Student accounts use **email authentication only**. There is no username requirement in the MVP.

### 6.2 Registration Flow

Registration is a staged process:

1. Student enters an email address.
2. CurriculumAI sends a one-time verification code to that email address.
3. Student enters the verification code.
4. CurriculumAI verifies the code.
5. Student enters a password.
6. Student enters the password again for confirmation.
7. The account is created.
8. The student is authenticated and redirected to the student dashboard/chat interface.

### 6.3 Verification Code

For the MVP:
- the verification code should be short and human-enterable, such as six digits;
- the code should expire after a short period; the initial target is 10 minutes;
- repeated invalid attempts should be limited;
- repeated resend requests should be rate-limited/cooldown protected;
- the verification code must not be stored as plain text;
- expired or successfully used codes must no longer be valid.

### 6.4 Passwords

Passwords must use Django's password hashing mechanisms.

CurriculumAI must never store recoverable plaintext passwords.

### 6.5 Forgot Password

Forgot-password functionality must use Django's established password-reset token mechanism rather than a custom password-recovery system.

Flow:

1. Student selects **Forgot password**.
2. Student enters their registered email.
3. CurriculumAI sends a secure, time-limited password-reset link.
4. Student follows the link and chooses a new password.
5. Django validates the reset token and saves the new password using secure password hashing.

The old password is never revealed.

### 6.6 Student Account Deletion

A registered student may permanently delete their own account.

The centred **My Account** page is a read-only overview of email and genuine
password-change time, with separate security pages and a compact Danger zone.
Unknown historical times display **Not available**; destructive actions must not
appear in the chat sidebar dropdown.

- Changing the sign-in email requires current-password confirmation and
  verification of the **new** mailbox. Old-mailbox access is not required. Browser-
  bound password proof expires after twenty minutes; six-digit codes are hashed,
  expire after ten minutes, allow five incorrect attempts and enforce a sixty-
  second resend cooldown. Only completion updates the existing account.
- Normal authenticated password changes require the current password and a
  matching, different new password satisfying Django policy, without an email
  code. They record the actual password-change time and retain the current
  session. Forgot Password remains a separate email-based recovery process.
- Account deletion requires explicit confirmation and the current password.
- Deletion has a two-minute, server-timed grace period with a clear red warning
  and an Undo action. Repeated requests do not extend the deadline.
- After expiry, the backend cleanup worker removes the account and owned history,
  even if the browser has closed. Undo is rejected at or after the deadline.
- Email/password changes are paused while deletion is pending; undo restores them.

Deleting the account must remove the student's account-owned persistent conversation data according to the application's deletion policy.

The administrator must not be given an MVP feature for manually reading or deleting individual student conversations.

---

## 7. Conversation History and Privacy

### 7.1 Automatic Saving

Authenticated student conversation history is saved automatically. There is no manual **Save History** action.

The UI should refer to this area as **Chats**, **History**, or equivalent.

### 7.2 Stored Conversation Data

A conversation may include:
- conversation title;
- student messages;
- CurriculumAI responses;
- response tier;
- fallback reason where applicable;
- citations and citation snapshots;
- timestamps required for application behaviour.

### 7.3 Encryption at Rest

Persistent conversation content for authenticated users must be encrypted before it is stored in PostgreSQL.

The encryption key must:
- remain on the backend;
- be stored in protected environment configuration;
- never be stored alongside encrypted conversation data in the database;
- never be exposed to the frontend.

Sensitive conversation fields such as message content and stored chat titles must be protected by this encryption design.

### 7.4 Conversation Ownership

Only the authenticated owner may:
- view a conversation;
- reopen it;
- rename it;
- delete it.

The administrator does not receive a feature for viewing decrypted student conversations in the MVP.

---

## 8. User Activity Status

CurriculumAI stores an internal `last_activity_at` value for registered student accounts.

An account is:
- **Active** when authenticated activity occurred within the previous 90 days;
- **Inactive** when no authenticated activity occurred for more than 90 days.

Authenticated activity may include login and authenticated use of the student application.

The administrator interface displays only:
- student email;
- Active/Inactive status.

The exact last-activity timestamp must not be exposed to the administrator interface.

---

## 9. Administrator Account

### 9.1 Administrator Authentication

The administrator area is protected and unavailable to normal student accounts.

### 9.2 Administrator Account Settings

**My Account** is a read-only overview of the current email and the last real
password-change time. Unknown historical dates display **Not available**.
Separate security pages handle changes to the authenticated administrator's own account:

- Email changes require the current password followed by verification of the
  **new** mailbox. Access to the old mailbox is not required. The six-digit code
  is hashed, expires after ten minutes, has a sixty-second resend cooldown and
  permits five incorrect attempts. Password proof is browser-bound and expires
  after twenty minutes. Only verified completion updates the existing account.
- Password changes require the current password and a matching, different new
  password that passes Django validators. No email code is required. The real
  password-change timestamp is recorded; the current session stays signed in.
- Forgot Password remains a separate email-based recovery flow. Losing both
  mailbox access and the password has no self-service recovery in this MVP.

Phone data remains supported by the backend but is not displayed in My Account
and is never used for SMS, verification or recovery. Role and permissions remain
unchanged by these own-account operations.

### 9.3 Administrator Account Deletion

The administrator account cannot be deleted through CurriculumAI.

---

## 10. Knowledge Corpus

### 10.1 Corpus Model

CurriculumAI uses one shared Computer Programming / Scala knowledge corpus.

The corpus may contain many individual knowledge sources, for example:
- PowerPoint lecture slide decks;
- PDF lecture material or textbooks;
- Word documents;
- approved website pages/URLs.

All successfully indexed sources participate in the same retrieval corpus.

A student does not choose a source before asking a question.

### 10.2 Supported MVP Source Types

The MVP supports:
- PowerPoint (`.pptx`);
- PDF (`.pdf`);
- Word document (`.docx`);
- website URL.

### 10.3 Maximum File Size

Maximum uploaded file size for the MVP:

**200 MB per uploaded file** (200,000,000 bytes; decimal megabytes)

The administrator source-ingestion interface must clearly display:

`Supported sources: PowerPoint (.pptx), PDF (.pdf), Word (.docx), and website URL — Maximum uploaded file size: 200 MB per file`

Uploaded files larger than the configured limit must be rejected with a clear administrator-facing message. Website URLs are not subject to the uploaded-file size limit, but must pass source validation and content-extraction checks.

### 10.4 Duplicate Sources

PDF, PowerPoint and Word files are identified by SHA-256 of their binary content.
Identical bytes are rejected before ingestion, even when the filename changes.
Different bytes remain uploadable even when filenames match. The upload queue
also prevents repeated identical file selections within the current batch.

Every surviving file source reserves its binary identity, including queued,
processing, indexed, failed and pending-deletion sources. Failed sources should
be retried. Only successful hard deletion releases the file for future upload.
Website URLs are excluded from this binary-file duplicate rule.

---

## 11. Multi-file Upload and Sequential Ingestion Queue

### 11.1 Batch Selection

The administrator may select multiple supported files in one upload action and may also submit supported website URLs as knowledge sources.

For robustness, uploaded files should be transferred to the backend as individual source uploads rather than requiring one extremely large combined HTTP request. Each uploaded file or website URL becomes its own knowledge-source record and enters the same ingestion queue.

### 11.2 Sequential Processing

Uploaded sources are placed in a FIFO ingestion queue.

Only **one knowledge source is processed at a time** in the MVP.

Example:

- File 1 — Processing
- File 2 — Queued
- File 3 — Queued
- File 4 — Queued

When File 1 completes or fails, File 2 automatically begins processing.

### 11.3 Queue Failure Isolation

Failure of one file must **not stop the ingestion queue**.

If File 3 fails:
- File 3 becomes `FAILED`;
- its failure details are recorded;
- File 4 begins automatically;
- remaining queued files continue normally.

### 11.4 Retry

A failed source has a **Try Again** action.

For the MVP, retry restarts the complete ingestion pipeline for that individual source from the beginning rather than attempting to resume from the failed stage.

Partial processing data from a failed attempt must not become retrieval-visible.

---

## 12. Knowledge-source Lifecycle Statuses

The MVP uses these main source states:

- `QUEUED`
- `PROCESSING`
- `INDEXED`
- `FAILED`
- `PENDING_DELETION`

Additional internal metadata should record:
- current ingestion stage;
- failed stage;
- administrator-safe error message;
- upload time;
- processing start/completion information where useful.

Only sources with status `INDEXED` are eligible for student retrieval.

---

## 13. Automatic Ingestion and Indexing Pipeline

After upload, CurriculumAI automatically prepares each knowledge source for retrieval.

The MVP pipeline consists of:

1. **Source Validation**
2. **Source Acquisition / Storage**
3. **Text Extraction**
4. **Text Cleaning / Normalisation**
5. **Chunking**
6. **Metadata Attachment**
7. **Embedding Generation**
8. **Vector Indexing**
9. **Final Verification**
10. **Ready for Retrieval**

A source must not be marked `INDEXED` until the complete required pipeline finishes successfully.

### 13.1 Source Metadata

Where available, source metadata must preserve enough information for traceable citations, including:
- source title;
- original filename for uploaded files, where applicable;
- source URL for website sources, where applicable;
- source type;
- page number for PDF content where available;
- slide number for PowerPoint content where available;
- document section/heading or other useful locator for Word/web content where available;
- internal source identifier.

### 13.2 Partial Failure Safety

If a pipeline fails after creating partial chunks or embeddings, the partial state must not be used by student retrieval.

The implementation may clean partial data immediately or retain it internally for debugging, but retrieval must search only successfully indexed sources.

---

## 14. Administrator Ingestion Progress UI

### 14.1 Layout

The ingestion interface should use a visually clear vertical list.

Each row/card represents one uploaded file.

The status appears prominently on the right side or equivalent responsive position.

### 14.2 Queued Sources

Queued files show a compact status such as:

`Queued`

### 14.3 Currently Processing Source

Only the currently processing file needs to expand to show detailed pipeline progression.

Example:

- ✓ Source Validation
- ✓ Source Acquisition / Storage
- ✓ Text Extraction
- ● Chunking
- ○ Metadata Attachment
- ○ Embedding Generation
- ○ Vector Indexing
- ○ Final Verification

The active stage must be named in the loading/progress message, for example:

`Generating vector embeddings...`

or:

`Indexing document chunks for semantic retrieval...`

The UI should be modern and visually engaging, using restrained colour, icons, progress indicators, cards, and subtle motion rather than a plain black-and-white installer appearance.

### 14.4 Keep-open Message

While ingestion is active, the interface should display a notice such as:

`Please keep CurriculumAI open while your knowledge sources are being prepared. You can monitor each source as it moves through the ingestion pipeline.`

The processing state should be backend-controlled so refreshing or revisiting the admin page does not cause the database to lose the known state of queued/processing sources.

### 14.5 Successful Source

A completed source should display:

`Ingestion successful — Ready for retrieval`

### 14.6 Failed Source

A failed source must show:
- filename;
- `FAILED` status;
- the exact pipeline stage that failed;
- a human-readable reason;
- a **Try Again** option.

Example:

`Week_06_Pattern_Matching.pdf — Failed at: Chunking — Try Again`

Raw exceptions, stack traces, secrets, database errors, and provider credentials must not be displayed to the administrator.

### 14.7 Batch Completion Summary

After all queued files have been attempted, the interface should summarise outcomes, for example:

- 18 sources ready for retrieval
- 2 sources failed

Failed sources do not cause the overall queue to be reported as a total system failure.

---

## 15. Knowledge-source Deletion

### 15.1 Delete Request

An administrator may request deletion of a knowledge source.

### 15.2 Two-minute Pending-deletion Period

Deletion uses a two-minute waiting period.

After Delete is selected:
- the source enters `PENDING_DELETION`;
- the administrator sees a countdown/status;
- an Undo action should be available during the two-minute period;
- the source must no longer be used for new retrieval while pending deletion.

### 15.3 Hard Delete

When the two-minute period expires without cancellation, CurriculumAI hard-deletes the source and source-owned retrieval data, including as applicable:
- uploaded source file;
- source record;
- source chunks;
- source embeddings/vector data.

### 15.4 Historical Conversations

Deleting a knowledge source must **not delete historical student conversations**.

Historical answers and their citation snapshots remain part of the conversation record.

If a historical citation references a source that has since been deleted, the student interface should show the preserved citation information and indicate:

`Source no longer available`

---

## 16. Knowledge-source Usage Statistics

The administrator dashboard should show aggregate usage of each knowledge source without exposing student conversation content.

A source is considered used when retrieved evidence from that source contributed to a Tier 1 response/citation.

The MVP should support an aggregate count of registered students who have received at least one response using that source.

The implementation may also derive a conversation count for the source where useful, provided this does not expose individual conversation content.

The administrator must not receive direct access to decrypted messages merely to calculate these statistics.

---

## 17. RAG Question-answering Pipeline

For every submitted question, CurriculumAI performs the following high-level process:

1. Receive the student's current question and relevant context from the current conversation.
2. Build the retrieval query needed to interpret the question in context.
3. Search the successfully indexed course corpus.
4. Retrieve relevant chunks from one or more sources.
5. Assess whether the retrieved evidence is sufficient for a course-grounded answer.
6. Route to Tier 1 or Tier 2 according to the rules below.

Retrieval searches across all currently `INDEXED` knowledge sources in the shared course corpus.

---

## 18. Tier 1 — Course-grounded Response

Tier 1 is used when sufficient relevant course evidence is identified.

The Tier 1 response must:
- use retrieved course evidence as context;
- answer the student's conceptual Scala question;
- clearly display a label such as `Course-grounded • Tier 1`;
- include source citations;
- preserve traceable source information such as source title and page/slide locator;
- avoid presenting unsupported material as though it came from the course corpus.

Tier 1 citation information is stored with the generated conversation history for authenticated users.

---

## 19. Tier 2 — External OpenAI Fallback

Tier 2 is used when retrieval completes successfully but insufficient relevant course evidence is identified.

The student must receive a clear notice such as:

`External AI • Tier 2`

and:

`Insufficient course source evidence was identified for this question. This response was generated by OpenAI and is not grounded in the course knowledge base.`

Tier 2 must not display course citations that imply course grounding.

---

## 20. Empty Corpus Behaviour

The application must not crash when there are no successfully indexed knowledge sources.

If no course corpus is currently available:
- CurriculumAI recognises that course evidence cannot be retrieved;
- it attempts the external OpenAI fallback;
- the response is clearly labelled as external/not course-grounded.

Example notice:

`No indexed course material is currently available. This response was generated by OpenAI and is not course-grounded.`

---

## 21. Retrieval and OpenAI Failure Behaviour

CurriculumAI should make a reasonable attempt to answer the student's question whenever technically possible.

### 21.1 Retrieval Succeeds and Evidence is Sufficient

Result:
- Tier 1 course-grounded answer;
- citations;
- Tier 1 label.

### 21.2 Retrieval Succeeds but Evidence is Insufficient

Result:
- OpenAI fallback attempted;
- Tier 2 response if successful;
- clearly labelled as external/not course-grounded.

### 21.3 Retrieval Fails Technically

Examples include retrieval-service failure, vector-query failure, or temporary database/retrieval problems.

CurriculumAI must:
- not falsely state that evidence was merely insufficient;
- inform the student that course retrieval is temporarily unavailable;
- still attempt to obtain an external OpenAI-generated answer.

If OpenAI succeeds, show a clear message such as:

`CurriculumAI was temporarily unable to search the course knowledge base. To avoid leaving your question unanswered, an external OpenAI-generated response is shown below. This response is not grounded in the course materials.`

### 21.4 Retrieval Fails and OpenAI Also Fails

If both course retrieval and external generation fail, CurriculumAI cannot safely provide an answer.

The system must display a friendly apology/error such as:

`Sorry, CurriculumAI couldn't generate an answer right now. The course-material retrieval service and the external AI service are currently unavailable. Please try again shortly.`

The system must not fabricate an answer or expose raw technical errors.

### 21.5 Internal Failure Classification

Where useful for debugging and testing, the backend may record internal categories such as:
- `INSUFFICIENT_EVIDENCE`
- `RETRIEVAL_FAILURE`
- `OPENAI_FAILURE`

These internal details do not need to be exposed verbatim to students.

### 21.6 Validated Technical Recovery

Tier 1 citation-validation, malformed-response and stale/ineligible-source failures
may attempt one Tier 2 general AI answer with a distinct safe explanation:
`CITATION_VALIDATION_FAILURE`, `RESPONSE_VALIDATION_FAILURE` or
`SOURCE_VERIFICATION_FAILURE`. They must not be labelled insufficient evidence.
Exact non-empty quotation mismatches first retain the existing single Tier 1
regeneration attempt. Failed citation recovery, including an insufficient-support
repair response, retains the citation-failure reason.

Tier 2 receives the original question and bounded history, never the rejected
answer or retrieved evidence. It uses its independently selected model and no
course citations. Rejected Tier 1 answers are not stored; successful student
fallbacks use encrypted persistence with their actual reason. Guests persist nothing.
Permissions, conversation integrity, database/query failures, encryption, persistence,
provider outages and explicit safety refusals must not trigger this new recovery.
Unsuccessful Tier 2 generation remains a controlled error; no fallback loops or
additional retrieval are introduced.

---

## 22. Citation Persistence

Citation information displayed to the student should be fixed at response-generation time rather than dynamically reconstructed later.

A stored citation may contain:
- message/response association;
- source identifier when still available;
- source-title snapshot;
- source-type snapshot;
- page/slide locator snapshot.

If the original source is later deleted, the stored citation snapshot remains visible in the historical conversation while indicating that the source is no longer available.

---

## 23. Privacy and Access-control Rules

The MVP must enforce these rules:

- Students can access only their own stored conversations.
- Guest chats are not stored as permanent account history.
- Persistent authenticated conversation content is encrypted at rest.
- Admin users cannot read individual student conversations through the application.
- Admin users cannot delete individual student conversations through the application.
- Admin user lists show student email and Active/Inactive status only.
- Exact student last-activity timestamps are not shown to admin users.
- Personal student information must not be unnecessarily submitted to external AI services.
- Backend secrets must never be returned to React.
- Passwords use Django password hashing and are never decryptable plaintext.

---

## 24. Admin Dashboard MVP

The administrator dashboard should remain focused and avoid unnecessary analytics or enterprise-management complexity.

Primary areas:

### Knowledge Sources
- multi-file upload;
- sequential ingestion queue;
- stage-by-stage processing progress;
- Indexed / Failed / Queued / Processing / Pending Deletion states;
- retry failed source;
- delete source;
- source usage count.

### Users
- registered student email;
- Active/Inactive status.

### Admin Account
- read-only My Account overview;
- password-confirmed change of email with new-mailbox verification;
- authenticated password change on a separate page.

---

## 25. Student Dashboard MVP

Primary student areas:
- New Chat;
- conversation history for authenticated users;
- automatic chat naming;
- rename chat;
- delete own chat;
- chat/question interface;
- Tier 1/Tier 2 labels;
- citations;
- login/logout;
- registration;
- forgot password;
- account settings/account deletion.

---

## 26. Evaluation Behaviour

During formal project evaluation, the administrator will stop changing the approved course corpus manually.

The MVP does not require a software-based corpus-lock feature.

The retrieval, chunking, embedding, routing, prompt, and model settings used for the formal evaluation should be documented and kept stable for the evaluation period.

---

## 27. Out of Scope for the MVP

The following are intentionally excluded from the MVP unless later approved:

- knowledge-source editing;
- manual re-index button;
- multiple courses;
- course selection by students;
- other programming languages;
- code execution;
- automatic program-output prediction;
- generated-code correctness evaluation;
- admin reading individual student conversations;
- admin deleting individual student conversations;
- complex analytics dashboards;
- large-scale institutional deployment;
- AI-generated chat titles requiring an additional model request;
- evaluation-corpus locking;
- editing individual stored source chunks through the UI.

---

## 28. Definition of Done for the MVP

The MVP is considered functionally complete when all of the following can be demonstrated end-to-end:

1. An administrator can authenticate.
2. The administrator can add multiple supported knowledge sources: PowerPoint (`.pptx`), PDF (`.pdf`), Word (`.docx`) files up to 200 MB each, and website URLs.
3. Uploaded sources enter a sequential queue and process one at a time.
4. The UI visibly reports each active ingestion stage.
5. An ingestion failure identifies the filename, failed stage, and understandable error without stopping the remaining queue.
6. A failed source can be retried independently.
7. A successful source is marked ready for retrieval.
8. The administrator can schedule source deletion, undo within two minutes, and allow hard deletion after the waiting period.
9. A deleted source is no longer available to retrieval.
10. Historical conversation citations survive source deletion and display `Source no longer available` where applicable.
11. A guest can ask a conceptual Scala question without logging in.
12. A student can register using email verification and create a password.
13. A registered student can log in, log out, and use forgot-password functionality.
14. Authenticated conversation history is saved automatically and encrypted at rest.
15. A registered student can view, reopen, rename, and delete their own conversations.
16. A registered student can delete their own account.
17. Multi-turn follow-up questions can use context from earlier turns in the same conversation.
18. Tier 1 retrieves from the indexed course corpus and returns a course-grounded answer with citations.
19. Insufficient course evidence causes a clearly labelled Tier 2 OpenAI fallback.
20. A technical retrieval failure still attempts an external OpenAI answer with transparent labelling.
21. If both retrieval and OpenAI fail, the student receives a friendly error rather than a fabricated answer.
22. The system does not crash when the indexed corpus is empty.
23. The administrator can view student email and Active/Inactive status without seeing exact last-activity timestamps.
24. The administrator can see aggregate usage information for knowledge sources without reading student conversation content.
25. The administrator can change their own email, phone number, and password but cannot delete the administrator account through the application.

---

## 29. Implementation Parameters Still to Be Finalised

The following are implementation/tuning decisions rather than unresolved product goals. They should be decided experimentally or during the relevant development increment:

- embedding model and vector dimension;
- chunk size and overlap;
- retrieval top-k;
- evidence-sufficiency/routing threshold;
- reranking, if needed;
- exact OpenAI model/version;
- email delivery provider;
- background queue/worker implementation;
- detailed parser handling for unusual or scanned PDFs;
- detailed parser handling for complex Word documents;
- website extraction rules for navigation, boilerplate, inaccessible pages, redirects, and dynamic content;
- exact batch size for embedding API requests;
- final deployment/startup packaging;
- detailed styling system and visual tokens.

These choices must not change the user-facing product behaviour defined above unless `PRODUCT.md` is intentionally revised.

---

## 30. Product Development Rule

Before implementing a major feature, developers and AI coding assistants should read this file and follow it as the current product specification.

Implementation should not silently add, remove, or redefine product behaviour. If a new requirement is agreed with the project supervisor, update `PRODUCT.md` first and then implement the change.
