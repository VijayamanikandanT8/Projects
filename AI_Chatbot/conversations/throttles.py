from rest_framework.throttling import ScopedRateThrottle


class GenerationThrottle(ScopedRateThrottle):
    """Rate-limits only POSTs (the calls that cost provider quota)."""
    scope_attr = "throttle_scope"

    def allow_request(self, request, view):
        if request.method != "POST":
            return True
        return super().allow_request(request, view)
