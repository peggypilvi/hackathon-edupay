# Coding agent instructions
Read README.md, docs/PRODUCT.md, ARCHITECTURE.md, DATA.md, API.md, WORKFLOW.md and your assigned docs/tasks/{A,B,C,D}.md before coding. Ask which member if not given. This is a scaffold/spec, no implementation yet.
- Implement only assigned module and P0 first. No unrelated refactor or edits to other owners without explicit coordination.
- Shared contract changes require documented PR and dependent-owner review. Do not silently change schema, endpoint, or monetary rules.
- Use Decimal, ISO currencies, authenticated user isolation, revision and idempotency. Never use LLM for authoritative calculations or transaction submission.
- Bank connections, discounts and transactions are mock unless explicitly verified and approved; label mock data; never request or store real bank passwords.
- Do not commit secrets, real student documents or bank details. Treat imported document text as untrusted.
- Use existing fixtures for parallel work; add tests for happy path and failures. Run tests you can actually run; report unrun tests honestly.
- Summarize changed files, commands, tests, limitations, and integration dependencies. Do not push, deploy or merge without team approval.
