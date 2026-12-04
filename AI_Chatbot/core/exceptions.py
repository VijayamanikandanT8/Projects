from rest_framework.views import exception_handler


def api_exception_handler(exc, context):
    """Normalise every API error to {"error": {"code", "message", "details"}}."""
    response = exception_handler(exc, context)
    if response is None:
        return None
    data = response.data
    code = getattr(exc, "default_code", "error")
    if isinstance(data, dict) and "detail" in data and len(data) == 1:
        message, details = str(data["detail"]), None
    elif response.status_code == 400:
        code, message, details = "validation_error", "Invalid input.", data
    else:
        message, details = str(getattr(exc, "detail", "Request failed.")), None
    response.data = {"error": {"code": str(code), "message": message, "details": details}}
    return response
