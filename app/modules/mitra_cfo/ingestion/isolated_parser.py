"""FI-P01: Isolated subprocess workbook parser with hard wall-clock deadline & bounded concurrency.

Uses Python standard-library multiprocessing ('spawn' context — safe on Windows & Linux CI),
zero shell execution, zero raw workbook logging, and deterministic terminate/kill cleanup.
"""

from __future__ import annotations

import multiprocessing
import queue
import threading
import time
from typing import Any

from fastapi import HTTPException, status

from app.modules.mitra_cfo.ingestion.parser import ParseIssue, ParseResult, parse_financial_workbook
from app.modules.mitra_cfo.ingestion.workbook_security import PARSE_TIMEOUT_SECONDS

MAX_CONCURRENT_PARSES = 2
_PARSE_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_PARSES)
_ACQUIRE_TIMEOUT_SECONDS = 0.05


def _subprocess_worker(
    content: bytes,
    filename: str,
    result_queue: Any,
    artificial_delay_seconds: float = 0.0,
) -> None:
    """Pure worker executed inside an isolated spawned subprocess."""
    try:
        if artificial_delay_seconds > 0.0:
            time.sleep(artificial_delay_seconds)
        parsed = parse_financial_workbook(content, filename=filename)
        result_queue.put(
            (
                "ok",
                {
                    "status": parsed.status,
                    "summary": parsed.summary,
                    "items": parsed.items,
                    "issues": [i.to_dict() for i in parsed.issues],
                },
            )
        )
    except Exception as exc:  # pragma: no cover - defensive safe boundary
        result_queue.put(("error", type(exc).__name__))


def _cleanup_process(proc: multiprocessing.process.BaseProcess) -> bool:
    """Terminate, kill if needed, reap, and close child process. Returns True if confirmed stopped."""
    stopped = True
    try:
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=1.0)
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=1.0)
        stopped = not proc.is_alive()
    except ValueError:
        # Already closed / reaped.
        return True
    except OSError:
        return False
    try:
        proc.close()
    except (ValueError, OSError):
        pass
    return stopped


def _tb_subprocess_worker(
    content: bytes,
    filename: str,
    result_queue: Any,
) -> None:
    """Pure worker executed inside an isolated spawned subprocess for TrialBalance statements."""
    from app.modules.mitra_cfo.engine.financial_statements import parse_trial_balance_workbook
    from app.modules.mitra_cfo.ingestion.workbook_security import WorkbookSecurityError

    try:
        payload = parse_trial_balance_workbook(content, filename=filename)
        result_queue.put(("ok", payload))
    except (WorkbookSecurityError, ValueError) as exc:
        result_queue.put(("validation_error", str(exc)))
    except Exception as exc:  # pragma: no cover - defensive safe boundary
        result_queue.put(("error", type(exc).__name__))


def _run_isolated(
    worker: Any,
    args_prefix: tuple[Any, ...],
    *,
    args_suffix: tuple[Any, ...] = (),
    timeout_seconds: float,
) -> tuple[str, Any]:
    """Run a worker callable in a spawned subprocess with bounded concurrency and hard deadline."""
    acquired = _PARSE_SEMAPHORE.acquire(blocking=True, timeout=_ACQUIRE_TIMEOUT_SECONDS)
    if not acquired:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Workbook processing capacity is temporarily busy. Please retry shortly.",
        )

    ctx = multiprocessing.get_context("spawn")
    res_queue = ctx.Queue(maxsize=1)
    proc = ctx.Process(
        target=worker,
        args=(*args_prefix, res_queue, *args_suffix),
        daemon=True,
    )
    try:
        proc.start()
        deadline = time.monotonic() + max(0.05, timeout_seconds)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                _cleanup_process(proc)
                raise HTTPException(
                    status_code=status.HTTP_408_REQUEST_TIMEOUT,
                    detail="Workbook processing exceeded the safety deadline and was terminated.",
                )
            try:
                kind, payload = res_queue.get(timeout=min(remaining, 0.1))
                break
            except queue.Empty:
                if not proc.is_alive():
                    # FI-P01-R01: Race condition fix - process died but may have one last result in queue.
                    try:
                        kind, payload = res_queue.get_nowait()
                        break
                    except queue.Empty:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="Workbook parser terminated unexpectedly without producing a result.",
                        ) from None

        proc.join(timeout=1.0)
        return kind, payload
    finally:
        _cleanup_process(proc)
        try:
            res_queue.close()
            res_queue.join_thread()
        except (OSError, ValueError):
            pass
        _PARSE_SEMAPHORE.release()


def parse_workbook_isolated(
    content: bytes,
    *,
    filename: str,
    timeout_seconds: float = PARSE_TIMEOUT_SECONDS,
    _test_delay_seconds: float = 0.0,
) -> ParseResult:
    """
    Parse a workbook in an isolated subprocess with hard deadline enforcement and bounded concurrency.
    Raises HTTP 503 if concurrent parse capacity is exhausted, HTTP 408 on hard timeout.
    """
    kind, payload = _run_isolated(
        _subprocess_worker,
        (content, filename),
        args_suffix=(_test_delay_seconds,),
        timeout_seconds=timeout_seconds,
    )
    if kind != "ok":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Workbook could not be safely parsed.",
        )
    issues = [
        ParseIssue(
            severity=i["severity"],
            code=i["code"],
            message=i["message"],
            source_sheet=i.get("source_sheet"),
            source_row=i.get("source_row"),
            field_name=i.get("field_name"),
        )
        for i in payload["issues"]
    ]
    return ParseResult(
        status=payload["status"],
        summary=payload["summary"],
        items=payload["items"],
        issues=issues,
    )


def parse_trial_balance_isolated(
    content: bytes,
    *,
    filename: str,
    timeout_seconds: float = PARSE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Parse a TrialBalance workbook in an isolated subprocess with bounded concurrency and deadline."""
    kind, payload = _run_isolated(
        _tb_subprocess_worker,
        (content, filename),
        timeout_seconds=timeout_seconds,
    )
    if kind == "validation_error":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(payload) or "Workbook failed validation.",
        )
    if kind != "ok":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Workbook could not be safely parsed.",
        )
    return payload
