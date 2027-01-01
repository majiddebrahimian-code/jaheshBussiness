# Jahesh content-agent scheduler

Apply the files to the project root. The compose file preserves the existing web service and adds `scheduler`; no Celery/Redis dependency is required.

1. Start web: `docker compose up -d web`
2. Apply migration: `docker compose exec web python manage.py migrate`
3. Run tests: `docker compose exec web python manage.py test content_agent`
4. Start scheduler: `docker compose up -d scheduler`
5. Logs: `docker compose logs -f scheduler`

Optional `.env` values:
- `CONTENT_AGENT_INTERVAL_SECONDS=86400`: interval per account after an attempt.
- `CONTENT_AGENT_POLL_SECONDS=60`: scheduler polling frequency.
- `CONTENT_AGENT_LEASE_SECONDS=3600`: execution lease, renewed in the background.
- `CONTENT_AGENT_TIMELINE_WINDOW=100`: expected maximum OneAPI response size. Do not lower this unless the provider response cap is known.
- `CONTENT_AGENT_RUN_LIMIT=10`: maximum jobs per stage per execution.

Manual execution: `docker compose exec web python manage.py run_content_agent --once --account 1 --force`. Force ignores the schedule interval, never an active lease. Do not run a manual pipeline concurrently with the scheduler. Stop the scheduler first if running the orchestrator directly outside this command.

OneAPI limitation: the supplied client exposes only the latest-tweets endpoint. It does not expose pagination or since_id. The collector selects by the last successful timestamp and refuses to advance if a full provider response does not reach that checkpoint. A gap is recorded as a partial execution; already pending jobs still continue. It requires recovery of missing posts or an explicit operator decision. It cannot detect an undocumented smaller provider cap, deleted posts, or posts omitted by the provider. First fetch uses the configured count; later fetches analyze only posts in the timestamp interval. Empty successful responses advance the checkpoint.

Recovery: an expired scheduler lease marks the prior running execution interrupted and resets its processing claims to pending. Existing stage-level idempotency and publication transaction remain responsible for avoiding duplicate work. A pending job is retried on the next scheduled run. Failed terminal jobs are not automatically reset. The lease is renewed during work; if renewal fails, the runner stops at the next guard. In-flight external calls cannot be canceled and are not fully fenced, so avoid manually clearing leases or running other workers concurrently. For multiple hosts or replicas, stronger distributed fencing would be required before scaling beyond one scheduler service.

Production: the supplied compose is development (bind mount and Django runserver). The scheduler is added there only. Deploy the management command as one supervised process in production, after migrations, using the production database and environment. Do not assume the local SQLite database is shared with a remote host.
