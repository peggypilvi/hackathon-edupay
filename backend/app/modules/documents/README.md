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

The Bedrock adapter uses D's shared Gateway. AWS mode currently disables the
generic upload extractor because an HTTP upload cannot establish trusted
synthetic-data provenance. A confirmed that the organizer permits fully
fictional financial documents for development/testing, but a server-managed
fixture path with D-reviewed provenance is not implemented yet; no document
bytes are sent to AWS from this endpoint. Arbitrary user uploads remain manual.
When the approved path is implemented, it must validate JSON against
`ImportDraft`; provider errors return 503 and malformed output is marked for
correction.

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
