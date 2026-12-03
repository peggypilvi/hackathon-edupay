# Documents backend

`schemas.py` defines the validated review payload for obligations, deductions,
incomes, excluded items, and page/quote evidence. `POST /api/v1/documents/import`
accepts PDF/JPEG/PNG files and an optional JSON `manual` form field. Uploaded
bytes are inspected in memory and discarded; only the content hash and metadata
are stored. The maximum is 15 MiB per file, 30 MiB per request, and 10 files.

An extractor can be injected as `app.state.document_extractor`, implementing
`DocumentExtractor.extract(content=..., mime_type=...)`. The default provider is
Bedrock. In local development `BEDROCK_MODE=mock` uses the shared Gateway Mock,
which returns an empty structured result rather than inventing payment items.
Users can correct the draft manually; invalid structured output is never
confirmed automatically.

The Bedrock adapter uses D's shared Gateway. In the local AWS demo opt-in,
the server matches every upload against the SHA-256 and size in the approved
synthetic sample_set manifest. Other uploads use manual review. Structured
results are validated against `ImportDraft`; unavailable AWS inference leaves
the uploaded files in manual review. See [AWS setup](../../../../docs/AWS_SETUP.md).

The prior Gemini integration and its synthetic-PDF smoke-test result are
historical only; Gemini support and its runtime dependency have been removed.
The earlier Nova Lite quota/throttling observations came from a different AWS
account and do not establish availability in the current Workshop Studio
profile. See [AWS setup](../../../../docs/AWS_SETUP.md) for profile setup and
the separately coordinated AWS text smoke test.

Workshop Studio short-lived credentials must stay in the local AWS profile
outside the repository. Docker Compose does not mount host AWS profiles; use
the single D-coordinated Gateway process for AWS calls. Never commit or share
AWS credentials, event access codes, or real financial documents. See
[AWS constraints](../../../../docs/AWS_CONSTRAINTS.md) for data and rate limits.

The import endpoint and confirmation endpoint require a verified UUID at
`request.state.user_id`. D's session integration must populate this server-side
value before the routes are usable. Confirmation checks the extraction revision,
persists only reviewed fields, deduplicates items by source identity, and returns
an `event_id`/revision for the C re-planning flow. C can retrieve retryable events
through `get_pending_document_events(user_id)` and mark the outcome with
`mark_document_event_processed(...)`.
