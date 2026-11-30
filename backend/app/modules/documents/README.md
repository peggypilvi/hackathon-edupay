# Documents backend

`schemas.py` defines the validated review payload for obligations, deductions,
incomes, excluded items, and page/quote evidence. `POST /api/v1/documents/import`
accepts PDF/JPEG/PNG files and an optional JSON `manual` form field. Uploaded
bytes are inspected in memory and discarded; only the content hash and metadata
are stored. The maximum is 15 MiB per file, 30 MiB per request, and 10 files.

An extractor can be injected as `app.state.document_extractor`, implementing
`DocumentExtractor.extract(content=..., mime_type=...)`. No Bedrock provider or
credentials are configured in this repository; without an extractor the API
returns a correction-needed review and accepts manual fields. Invalid structured
output is never confirmed automatically.

The default provider uses Amazon Bedrock's Converse API when `BEDROCK_MODEL_ID`
is set to a real model ID. Set `AWS_REGION` (or `AWS_DEFAULT_REGION`) and provide
credentials through the AWS SDK credential chain. Docker Compose forwards AWS
credential environment variables when supplied by the host; do not commit them.
The selected model must support PDF document blocks and JPEG/PNG image blocks.
The adapter sends one file per request, asks for JSON matching `ImportDraft`, and
lets the existing Pydantic validation and review step reject or correct output.
Provider errors return 503; malformed model output is marked for correction.

No raw file is stored by this adapter, but document bytes are sent to Bedrock.
Before using real financial documents, confirm the account, model, region, and
data-retention policy approved for the project. The model needs
`bedrock:InvokeModel` permission for the selected inference target.

The import endpoint and confirmation endpoint require a verified UUID at
`request.state.user_id`. D's session integration must populate this server-side
value before the routes are usable. Confirmation checks the extraction revision,
persists only reviewed fields, deduplicates items by source identity, and returns
an `event_id`/revision for the C re-planning flow. C can retrieve retryable events
through `get_pending_document_events(user_id)` and mark the outcome with
`mark_document_event_processed(...)`.
