"""普通员工在管理后台的最小只读访问边界。"""

from contextvars import ContextVar, Token


_request_scope: ContextVar[tuple[str, str] | None] = ContextVar("staff_request_scope", default=None)

_STAFF_READ_ONLY_ENDPOINTS = {
    ("GET", "/api/v1/admin/today-appointments"),
    ("GET", "/api/v1/admin/live-service-position-map"),
    ("GET", "/api/v1/admin/v2/selection-sessions"),
}

# Store staff (role=staff) may read the consented member-data views opened to
# every store employee, plus the read-only AI reference calls (AI calls write
# audit rows only; they never mutate member/business data). Management and
# write endpoints remain outside this allowlist.
_STAFF_MEMBER_DATA_PREFIXES = (
    "/api/v1/admin/v2/manager/member-directory",
    "/api/v1/admin/v2/manager/member-records/",
    "/api/v1/admin/v2/manager/revenue-overview",
    "/api/v1/admin/v2/manager/wellness-overview",
)
_STAFF_AI_REFERENCE_ENDPOINTS = {
    ("POST", "/api/v1/admin/v2/manager/ai/member-analysis"),
    ("POST", "/api/v1/admin/v2/manager/ai/ask"),
    ("POST", "/api/v1/admin/v2/manager/ai/store-advice"),
    ("POST", "/api/v1/admin/v2/manager/ai/member-segments"),
}


def bind_staff_request_scope(method: str, path: str) -> Token:
    return _request_scope.set((method.upper(), path))


def reset_staff_request_scope(token: Token) -> None:
    _request_scope.reset(token)


def staff_read_only_request_allowed() -> bool:
    """Only the PRD-approved store-operation read endpoints are available to staff."""
    method_and_path = _request_scope.get()
    if method_and_path in _STAFF_READ_ONLY_ENDPOINTS:
        return True
    if method_and_path in _STAFF_AI_REFERENCE_ENDPOINTS:
        return True
    if method_and_path is None:
        return False
    method, path = method_and_path
    if method == "GET" and any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in _STAFF_MEMBER_DATA_PREFIXES):
        return True
    return method == "GET" and path.startswith("/api/v1/admin/service-positions/") and path.endswith("/qr-link")
