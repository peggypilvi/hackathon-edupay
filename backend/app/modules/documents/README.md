# Documents backend

`schemas.py` defines the validated review payload for obligations, deductions,
incomes, excluded items, and page/quote evidence. `POST /api/v1/documents/import`
accepts PDF/JPEG/PNG files and an optional JSON `manual` form field. Uploaded
bytes are inspected in memory and discarded; only the content hash and metadata
are stored. The maximum is 15 MiB per file, 30 MiB per request, and 10 files.

An extractor can be injected as `app.state.document_extractor`, implementing
`DocumentExtractor.extract(content=..., mime_type=...)`. Without provider
credentials the API returns a correction-needed review and accepts manual
fields. Invalid structured output is never confirmed automatically.

The temporary demo provider is Gemini Developer API. Set
`DOCUMENT_EXTRACTION_PROVIDER=gemini`, `GEMINI_API_KEY`, and optionally
`GEMINI_MODEL_ID`; the default model is `gemini-3.1-flash-lite`. The Gemini SDK
sends one PDF/JPEG/PNG per request and requests JSON matching `ImportDraft`
through its structured-output configuration. The existing Pydantic validation
and review step still reject or correct output before confirmation. Provider
errors return 503; malformed model output is marked for correction. Docker
Compose forwards the Gemini API key from the host environment; never commit it.
The model supports PDF input and structured outputs and currently has a free
API tier; see the [model card](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite)
and [pricing](https://ai.google.dev/gemini-api/docs/pricing).

This is a temporary demo choice because Nova Lite's on-demand per-model
tokens-per-minute quota was 0 in the AWS account, and the synthetic live test
was throttled. The account's 150,000,000 Cross-Model Max Tokens Per Day limit
does not itself provide Nova Lite on-demand throughput. The Bedrock adapter is
retained for a possible return: set `DOCUMENT_EXTRACTION_PROVIDER=bedrock`,
`BEDROCK_MODEL_ID`, `AWS_REGION` (or `AWS_DEFAULT_REGION`), and provide
credentials through the AWS SDK credential chain. Docker Compose forwards AWS
credential environment variables when supplied by the host. The earlier
synthetic test returned `ThrottlingException: Too many tokens per day`; do not
retry Bedrock until the model quota or AWS throttle reason is clarified.

A synthetic PDF live smoke test against Gemini succeeded and its response
passed `ImportDraft` validation. One request temporarily returned `503
UNAVAILABLE` due to model demand; a later retry succeeded. This verifies model
access and extraction for synthetic input only; the full import API still
requires D's verified session integration.

The demo uses Gemini's free tier, which has model-specific rate limits. Google's
terms say unpaid-service prompts, documents, and responses may be used to
improve products and may be reviewed by humans. Use only synthetic or
de-identified fixtures; do not submit real financial documents or sensitive,
confidential, or personal information. See Google's
[Gemini API terms](https://ai.google.dev/gemini-api/terms), which also restrict
use in applications directed to or likely to be accessed by people under 18.

The AWS CLI `aws login` credential provider is not directly available to this
project's current Boto3 environment without the optional `botocore[crt]`
dependency. For local smoke tests, use short-lived credentials exported by
`aws configure export-credentials --profile edupay --format process` as process
environment variables; do not save them in project files. Docker Compose only
forwards AWS credential environment variables and does not mount AWS profiles.
Changing that shared Compose behavior requires D's review.

No raw file is stored by this adapter, but document bytes are sent to the
configured provider. Before using real financial documents, confirm the
provider, model, terms, and data-retention policy approved for the project. The
Bedrock model needs `bedrock:InvokeModel` permission for its inference target.

The import endpoint and confirmation endpoint require a verified UUID at
`request.state.user_id`. D's session integration must populate this server-side
value before the routes are usable. Confirmation checks the extraction revision,
persists only reviewed fields, deduplicates items by source identity, and returns
an `event_id`/revision for the C re-planning flow. C can retrieve retryable events
through `get_pending_document_events(user_id)` and mark the outcome with
`mark_document_event_processed(...)`.
