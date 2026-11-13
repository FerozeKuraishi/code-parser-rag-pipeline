# Build workflow

Read `spec/Local build spec code knowledge base for AI-DLC.md` before changing pipeline behavior.

The user requests local agents for implementation and tests wherever practical. Use local Ollama workers for bounded tasks; the cloud orchestrator defines contracts, reviews changes, and independently validates results. Do not silently substitute cloud workers for local workers.

Build one spec milestone at a time. Record commands, evidence, limitations, and the next milestone in `docs/build-status.md`.

Before each chunker, write fixtures and a failing test. Keep tests that exercise real behavior, especially idempotency, access controls, atomic sync, and citations. Never log source content or secrets at info level.

Keep bootstrap downloads separate from runtime operations. Runtime uses local services and public Git repositories; Bedrock remains disabled unless explicitly enabled by the user.

Generated data, local credentials, worker transcripts, virtual environments, and downloaded binaries must remain gitignored. Never overwrite the original spec.
