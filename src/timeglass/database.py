"""PostgreSQL metadata and leased job ownership. No hosted service required."""

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, create_engine, or_, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from timeglass.models import Capsule, canonical, digest, identifier


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class CapsuleRecord(Base):
    __tablename__ = "capsules"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    checksum: Mapped[str] = mapped_column(String(64))
    project: Mapped[str] = mapped_column(String(120), index=True)
    revision: Mapped[str] = mapped_column(String(200))
    action_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    fixture: Mapped[str | None] = mapped_column(String(80), nullable=True)
    complete: Mapped[bool | None] = mapped_column(nullable=True)
    failure_signature: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=identifier)
    capsule_id: Mapped[str] = mapped_column(ForeignKey("capsules.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    checkpoint: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class JobEvent(Base):
    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AIReport(Base):
    __tablename__ = "ai_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    capsule_id: Mapped[str] = mapped_column(ForeignKey("capsules.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(200))
    report: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class CaptureSession(Base):
    __tablename__ = "capture_sessions"
    id: Mapped[str] = mapped_column(String(80), primary_key=True, default=identifier)
    project: Mapped[str] = mapped_column(String(120))
    fixture: Mapped[str] = mapped_column(String(80))
    revision: Mapped[str] = mapped_column(String(200))
    policy: Mapped[dict[str, Any]] = mapped_column(JSON)
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    closed: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LeaseLost(Exception):
    pass


class Repository:
    def __init__(self, url: str) -> None:
        if not url.startswith("postgresql+psycopg://"):
            raise ValueError("TIMEGLASS_DATABASE_URL must use postgresql+psycopg://")
        self.engine: Engine = create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})

    def healthy(self) -> bool:
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            if connection.scalar(text("SELECT version_num FROM alembic_version")) != "0003":
                raise ValueError("database migration revision is not supported")
        return True

    def save_capsule(self, capsule: Capsule, checksum: str) -> None:
        with Session(self.engine) as session, session.begin():
            existing = session.get(CapsuleRecord, capsule.id)
            if existing:
                if existing.checksum != checksum:
                    raise ValueError("capsule id already exists with different content")
                return
            session.add(
                CapsuleRecord(
                    id=capsule.id,
                    checksum=checksum,
                    project=capsule.project,
                    revision=capsule.revision,
                    action_count=len(capsule.actions),
                    fixture=capsule.fixture,
                    complete=capsule.complete,
                    failure_signature=digest(capsule.predicate.model_dump()),
                )
            )

    def checksum(self, capsule_id: str) -> str:
        with Session(self.engine) as session:
            record = session.get(CapsuleRecord, capsule_id)
            if record is None:
                raise KeyError(capsule_id)
            return record.checksum

    def index_capsule(self, capsule: Capsule) -> None:
        with Session(self.engine) as session, session.begin():
            record = session.get(CapsuleRecord, capsule.id)
            if record is None:
                raise KeyError(capsule.id)
            record.fixture = capsule.fixture
            record.complete = capsule.complete
            record.failure_signature = digest(capsule.predicate.model_dump())

    def capsules(self, *, limit: int = 50, offset: int = 0, query: str = "", project: str = "", revision: str = "", complete: bool | None = None, outcome: str = "", recorded_after: datetime | None = None, failure_signature: str = "") -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            statement = select(CapsuleRecord)
            if query:
                statement = statement.where(or_(CapsuleRecord.project.ilike(f"%{query}%"), CapsuleRecord.revision.ilike(f"%{query}%")))
            if project:
                statement = statement.where(CapsuleRecord.project == project)
            if revision:
                statement = statement.where(CapsuleRecord.revision == revision)
            if complete is not None:
                statement = statement.where(CapsuleRecord.complete == complete)
            if recorded_after:
                statement = statement.where(CapsuleRecord.created_at >= recorded_after)
            if failure_signature:
                statement = statement.where(CapsuleRecord.failure_signature == failure_signature)
            if outcome:
                replay_job = select(Job.id).where(Job.capsule_id == CapsuleRecord.id, Job.kind == "replay")
                statement = statement.where(~replay_job.exists() if outcome == "untried" else replay_job.where(Job.state == "succeeded", Job.result["outcome"].as_string() == outcome).exists())
            rows = session.scalars(
                statement.order_by(CapsuleRecord.created_at.desc()).limit(limit).offset(offset)
            ).all()
            return [
                {
                    "id": row.id,
                    "project": row.project,
                    "revision": row.revision,
                    "actions": row.action_count,
                    "created_at": row.created_at.isoformat(),
                    "fixture": row.fixture,
                    "complete": row.complete,
                    "failure_signature": row.failure_signature,
                }
                for row in rows
            ]

    def enqueue(
        self, capsule_id: str, kind: Literal["replay", "minimize", "explain", "verify_export"], config: dict[str, Any]
    ) -> str:
        self.checksum(capsule_id)
        with Session(self.engine) as session, session.begin():
            job = Job(capsule_id=capsule_id, kind=kind, config=config)
            session.add(job)
            session.flush()
            session.add(JobEvent(job_id=job.id, data={"state": "queued"}))
            return job.id

    def claim(self, *, lease_seconds: int = 60) -> dict[str, Any] | None:
        with Session(self.engine) as session, session.begin():
            # Expired jobs are retryable up to three attempts; stale owners are fenced by token.
            exhausted = (
                update(Job)
                .where(Job.state == "running", Job.lease_until < now(), Job.attempts >= 3)
                .values(state="failed", error="worker lease expired after retry limit", lease_token=None)
            )
            session.execute(exhausted)
            job = session.scalar(
                select(Job)
                .where(
                    or_(Job.state == "queued", (Job.state == "running") & (Job.lease_until < now())),
                    Job.attempts < 3,
                )
                .order_by(Job.created_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if job is None:
                return None
            if job.cancel_requested:
                job.state = "cancelled"
                return None
            job.state = "running"
            job.attempts += 1
            job.lease_token = identifier()
            job.lease_until = now() + timedelta(seconds=lease_seconds)
            session.flush()
            session.add(JobEvent(job_id=job.id, data={"state": "running", "attempt": job.attempts}))
            return {
                "id": job.id,
                "capsule_id": job.capsule_id,
                "kind": job.kind,
                "config": job.config,
                "lease_token": job.lease_token,
                "checkpoint": job.checkpoint,
            }

    def heartbeat(self, job_id: str, token: str) -> bool:
        with Session(self.engine) as session, session.begin():
            job = session.scalar(
                select(Job)
                .where(
                    Job.id == job_id,
                    Job.lease_token == token,
                    Job.state == "running",
                    Job.lease_until > now(),
                )
                .with_for_update()
            )
            if job is None:
                raise LeaseLost("job lease no longer belongs to this worker")
            job.lease_until = now() + timedelta(seconds=60)
            return job.cancel_requested

    def finish(
        self, job_id: str, token: str, *, result: dict[str, Any] | None = None, error: str | None = None
    ) -> None:
        with Session(self.engine) as session, session.begin():
            job = session.scalar(
                select(Job)
                .where(
                    Job.id == job_id,
                    Job.lease_token == token,
                    Job.state == "running",
                    Job.lease_until > now(),
                )
                .with_for_update()
            )
            if job is None:
                raise LeaseLost("stale worker cannot publish a result")
            job.state = "cancelled" if job.cancel_requested else "failed" if error else "succeeded"
            job.result = None if job.cancel_requested else result
            job.error = error
            job.lease_token = None
            job.lease_until = None
            job.finished_at = now()
            session.add(JobEvent(job_id=job.id, data={"state": job.state, "error": error}))

    def cancel(self, job_id: str) -> None:
        with Session(self.engine) as session, session.begin():
            job = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
            if job is None:
                raise KeyError(job_id)
            if job.state in {"queued", "running"}:
                job.cancel_requested = True
                if job.state == "queued":
                    job.state = "cancelled"
                session.add(JobEvent(job_id=job.id, data={"state": job.state, "cancel_requested": True}))

    def job(self, job_id: str) -> dict[str, Any]:
        with Session(self.engine) as session:
            job = session.get(Job, job_id)
            if job is None:
                raise KeyError(job_id)
            return {
                "id": job.id,
                "capsule_id": job.capsule_id,
                "kind": job.kind,
                "state": job.state,
                "attempts": job.attempts,
                "result": job.result,
                "error": job.error,
                "cancel_requested": job.cancel_requested,
                "created_at": job.created_at.isoformat(),
                "finished_at": job.finished_at.isoformat() if job.finished_at else None,
                "progress": {
                    key: value
                    for key, value in (job.checkpoint or {}).items()
                    if key in {"attempts", "stage", "reason", "baseline", "final", "current_actions"}
                },
            }

    def jobs(self, capsule_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with Session(self.engine) as session:
            ids = session.scalars(
                select(Job.id)
                .where(Job.capsule_id == capsule_id)
                .order_by(Job.created_at.desc())
                .limit(limit)
            ).all()
        return [self.job(job_id) for job_id in ids]

    def save_checkpoint(self, job_id: str, token: str, checkpoint: dict[str, Any]) -> None:
        with Session(self.engine) as session, session.begin():
            job = session.scalar(
                select(Job)
                .where(
                    Job.id == job_id,
                    Job.lease_token == token,
                    Job.state == "running",
                    Job.lease_until > now(),
                )
                .with_for_update()
            )
            if job is None:
                raise LeaseLost("stale worker cannot publish checkpoints")
            job.checkpoint = checkpoint
            event = {
                key: value for key, value in checkpoint.items() if key in {"attempts", "stage", "reason"}
            }
            if "current" in checkpoint:
                event["current_actions"] = len(checkpoint["current"]["actions"])
            session.add(JobEvent(job_id=job.id, data=event))

    def events(self, job_id: str, after: int = 0) -> list[dict[str, Any]]:
        self.job(job_id)
        with Session(self.engine) as session:
            return [
                {"id": event.id, "data": event.data}
                for event in session.scalars(
                    select(JobEvent)
                    .where(JobEvent.job_id == job_id, JobEvent.id > after)
                    .order_by(JobEvent.id)
                    .limit(200)
                )
            ]

    def cached_report(self, cache_key: str) -> dict[str, Any] | None:
        with Session(self.engine) as session:
            report = session.get(AIReport, cache_key)
            return report.report if report else None

    def save_report(
        self, cache_key: str, capsule_id: str, provider: str, model: str, report: dict[str, Any]
    ) -> None:
        from sqlalchemy.dialects.postgresql import insert

        with self.engine.begin() as connection:
            connection.execute(
                insert(AIReport)
                .values(
                    id=cache_key,
                    capsule_id=capsule_id,
                    provider=provider,
                    model=model,
                    report=report,
                    created_at=now(),
                )
                .on_conflict_do_nothing(index_elements=[AIReport.id])
            )

    def start_capture(self, project: str, fixture: str, revision: str, policy: dict[str, Any]) -> str:
        with Session(self.engine) as session, session.begin():
            record = CaptureSession(
                project=project,
                fixture=fixture,
                revision=revision,
                policy=policy,
                data={"actions": [], "dependencies": [], "controlled_values": [], "ingestions": {}},
            )
            session.add(record)
            session.flush()
            return record.id

    def append_capture(self, capture_id: str, batch: dict[str, Any]) -> None:
        from timeglass.policy import CapturePolicy

        with Session(self.engine) as session, session.begin():
            record = session.scalar(
                select(CaptureSession).where(CaptureSession.id == capture_id).with_for_update()
            )
            if record is None:
                raise KeyError(capture_id)
            if record.closed:
                raise ValueError("capture is already finalized")
            policy = CapturePolicy.model_validate(record.policy)
            if (now() - record.created_at).total_seconds() > policy.max_duration_seconds:
                raise ValueError("capture session expired")
            data = {**record.data}
            if batch["ingestion_id"] in data["ingestions"]:
                from timeglass.models import digest

                if data["ingestions"][batch["ingestion_id"]] != digest(batch):
                    raise ValueError("idempotency key was reused with different data")
                return
            for key in ("actions", "dependencies", "controlled_values"):
                data[key] = [*data[key], *policy.redact(batch[key])]
            from timeglass.sdk import safe_url

            for action in data["actions"]:
                action["request"]["path"] = safe_url(action["request"]["path"])
            for dependency in data["dependencies"]:
                dependency["url"] = safe_url(dependency["url"])
            from timeglass.models import digest

            data["ingestions"] = {**data["ingestions"], batch["ingestion_id"]: digest(batch)}
            if (
                len(data["actions"]) > policy.max_actions
                or len(data["dependencies"]) > policy.max_dependencies
                or len(canonical(data).encode()) > 8 * 1024 * 1024
            ):
                raise ValueError("capture session exceeds configured limits")
            record.data = data

    def capture(self, capture_id: str) -> dict[str, Any]:
        with Session(self.engine) as session:
            record = session.get(CaptureSession, capture_id)
            if record is None:
                raise KeyError(capture_id)
            return {
                "id": record.id,
                "project": record.project,
                "fixture": record.fixture,
                "revision": record.revision,
                "data": record.data,
                "closed": record.closed,
                "created_at": record.created_at.isoformat(),
            }

    def close_capture(self, capture_id: str, expected_data: dict[str, Any]) -> None:
        with Session(self.engine) as session, session.begin():
            record = session.scalar(
                select(CaptureSession).where(CaptureSession.id == capture_id).with_for_update()
            )
            if record is None:
                raise KeyError(capture_id)
            if record.data != expected_data:
                raise ValueError("capture changed during finalization; retry")
            record.closed = True

    def references(self) -> set[str]:
        with Session(self.engine) as session:
            result = set(session.scalars(select(CapsuleRecord.checksum)))
            reports: list[dict[str, Any] | None] = list(session.scalars(select(Job.result).where(Job.kind == "verify_export", Job.state == "succeeded")))
            for report in reports:
                if report and isinstance(report.get("export_checksum"), str):
                    result.add(report["export_checksum"])
            return result
