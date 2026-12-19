from django.http import HttpRequest


def wants_fragment(request: HttpRequest) -> bool:
    """True for an HTMX swap. Only picks the template: the permission check ran before."""
    headers = request.headers
    return (
        headers.get("HX-Request") == "true"
        and "HX-Boosted" not in headers
        and "HX-History-Restore-Request" not in headers
    )
