"""A local MCP server for private application logs. The data is mocked for now.

    uv run logs_mcp.py    serve the tools over stdio (agent.py starts it for you)

The orchestrator in agent.py starts this file as a child process and talks MCP over stdin and
stdout. The logs never leave the microVM: they are the private logs that the AWS DevOps Agent
cannot see. To use real logs, keep the three tool signatures and replace LOGS with a reader
for your log store.
"""

from datetime import datetime, timedelta, timezone

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("private-logs")

# One incident, told by three services: a payments deploy 31 minutes ago lowered the connection pool
# timeout, payments calls started to time out, and checkout returned 502 to customers. One
# line leaks a customer email, so the security reviewer has something real to flag.
NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)  # the incident is live
LOGS = [
    (-31, "payments", "INFO", "deploy payments v2.14.0 started by pipeline payments-prod"),
    (-28, "payments", "INFO", "config reloaded: db.pool.max=5 (was 50), db.timeout_ms=30000"),
    (-25, "payments", "WARN", "db pool exhausted, 5/5 connections in use, 112 requests queued"),
    (-24, "payments", "ERROR", "POST /charge timed out after 30000 ms, order=88213"),
    (-24, "checkout", "ERROR", "upstream payments returned 504, order=88213, responded 502"),
    (-22, "checkout", "ERROR", "upstream payments returned 504, order=88219, responded 502"),
    (-21, "checkout", "WARN", "retry storm: 340 retries to payments in 60 s"),
    (-20, "payments", "ERROR", "charge failed for customer jane.doe@example.com, card ending 4242"),
    (-18, "catalog", "INFO", "GET /products 200 p99=41 ms"),
    (-15, "checkout", "ERROR", "error rate 38% over 5 min, alarm checkout-5xx in ALARM"),
    (-9, "payments", "ERROR", "POST /charge timed out after 30000 ms, order=88301"),
    (-2, "checkout", "ERROR", "upstream payments returned 504, order=88342, responded 502"),
]


def _rows(service: str | None = None, minutes: int = 60) -> list[str]:
    """Return the log lines of one service, or of all, from the last `minutes` minutes."""
    since = NOW - timedelta(minutes=minutes)
    rows = []
    for offset, svc, level, text in LOGS:
        at = NOW + timedelta(minutes=offset)
        if at >= since and (service is None or svc == service):
            rows.append(f"{at:%Y-%m-%dT%H:%M:%SZ} {svc} {level} {text}")
    return rows


@mcp.tool()
def list_services() -> list[str]:
    """List the services that write private application logs."""
    return sorted({svc for _, svc, _, _ in LOGS})


@mcp.tool()
def search_logs(query: str, service: str | None = None, minutes: int = 60) -> list[str]:
    """Return the log lines that contain `query`, case-insensitive, newest last.

    Args:
        query: text to look for, for example "timeout" or an order id.
        service: one service name from list_services, or omit it for every service.
        minutes: how far back to look, 60 by default.
    """
    return [row for row in _rows(service, minutes) if query.lower() in row.lower()]


@mcp.tool()
def recent_errors(service: str | None = None, minutes: int = 60) -> list[str]:
    """Return the WARN and ERROR lines from the last `minutes` minutes, newest last.

    Args:
        service: one service name from list_services, or omit it for every service.
        minutes: how far back to look, 60 by default.
    """
    return [row for row in _rows(service, minutes) if " WARN " in row or " ERROR " in row]


if __name__ == "__main__":
    mcp.run()  # stdio
