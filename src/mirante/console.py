"""What the terminal shows while the app runs: a banner once it listens, one
line per question, and a goodbye on Ctrl+C. Library logs (ADK, httpx, uvicorn)
stay quiet unless MIRANTE_DEBUG is set, so nobody waits for a "done" message
that never comes: the answers appear in the browser."""

from __future__ import annotations

import logging
import os
import sys

import uvicorn


def debug() -> bool:
    return os.getenv("MIRANTE_DEBUG", "").lower() not in ("", "0", "false", "no")


class _Format(logging.Formatter):
    """Our own lines as they are; anything else with its level and logger."""

    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        if record.exc_info:
            msg += "\n" + self.formatException(record.exc_info)
        if record.name == "mirante":
            return msg
        return f"{record.levelname.lower()}: {record.name}: {msg}"


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_Format())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO if debug() else logging.WARNING)
    logging.getLogger("mirante").setLevel(logging.INFO)
    if not debug():
        # A failed question already prints one line ("question failed ..."), and the
        # browser shows the reason: hide ADK's long tracebacks of the same failure.
        logging.getLogger("google_adk").setLevel(logging.CRITICAL)


def where() -> str:
    """Which of the app's runs this is, in the words of the lab."""
    if os.getenv("K_SERVICE"):
        return f"on Cloud Run (service {os.environ['K_SERVICE']})"
    place = "in Cloud Shell" if os.getenv("CLOUD_SHELL") == "true" else "on this machine"
    return place


def banner(host: str, port: int, source: str, agent: str, data_agent: bool) -> str:
    data = "made-up sample numbers" if source == "sample" else "BigQuery"
    agents = f"agent {agent}" if agent else "agent off"
    if agent:
        agents += ", data agent " + ("on" if data_agent else "off")
    lines = [f"✅ Mirante BI is running {where()} · data: {data} · {agents}"]
    if os.getenv("K_SERVICE"):
        return lines[0]
    if os.getenv("CLOUD_SHELL") == "true":
        lines.append(f"   Open it: Web Preview (top right of Cloud Shell) › Preview on port {port}")
    else:
        lines.append(f"   Open it: http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}")
    lines += [
        "   Answers appear in the browser; this terminal only prints one line per question.",
        "   This terminal stays busy while the app runs: press Ctrl+C when you are done,",
        "   then go on to the next task.",
    ]
    return "\n".join(lines)


class Server(uvicorn.Server):
    """uvicorn that prints the banner once it really listens."""

    def __init__(self, config: uvicorn.Config, message: str):
        super().__init__(config)
        self.message = message

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets)
        if self.started:
            print("\n" + self.message + "\n", file=sys.stderr, flush=True)


def serve(app, host: str, port: int, message: str) -> None:
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_config=None,  # keep our handler
        log_level="info" if debug() else "warning",
        access_log=debug(),
    )
    try:
        Server(config, message).run()
    except KeyboardInterrupt:  # uvicorn shuts down cleanly, then raises the signal again
        pass
    if not os.getenv("K_SERVICE"):
        print("\nApp stopped. Go on to the next task.", file=sys.stderr, flush=True)
