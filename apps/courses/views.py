import logging

from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from apps.accounts.models import Role
from apps.core.permissions import role_required

from .models import MATERIAL_EXTENSIONS, Course, Material
from .signing import make_file_token, read_file_token

logger = logging.getLogger(__name__)


@role_required(Role.STUDENT, Role.PROFESSOR)
@never_cache
@require_safe
def course_list(request: HttpRequest) -> HttpResponse:
    courses = (
        Course.objects.visible_to(request.user)
        .select_related("programme", "professor")
        .distinct()
        .order_by("code")
    )
    return render(request, "courses/list.html", {"courses": courses})


@role_required(Role.STUDENT, Role.PROFESSOR)
@never_cache
@require_safe
def course_detail(request: HttpRequest, pk: int) -> HttpResponse:
    queryset = Course.objects.visible_to(request.user).select_related("programme", "professor")
    course = get_object_or_404(queryset, pk=pk)
    materials = course.materials.order_by("-created_at", "-pk")
    return render(request, "courses/detail.html", {"course": course, "materials": materials})


@role_required(Role.STUDENT, Role.PROFESSOR)
@never_cache
@require_safe
def material_link(request: HttpRequest, pk: int) -> HttpResponse:
    """Hand a user with access a short-lived signed link to the file.

    Anyone without access gets 403, whether or not the material exists, so ids reveal nothing."""
    material = Material.objects.visible_to(request.user).filter(pk=pk).first()
    if material is None:
        raise PermissionDenied
    token = make_file_token(material, request.user)
    return redirect("courses:material_file", token=token)


@role_required(Role.STUDENT, Role.PROFESSOR)
@never_cache
@require_safe
def material_file(request: HttpRequest, token: str) -> HttpResponse:
    """Serve the file for a genuine, fresh link made for this user, if they still have access."""
    material_id = read_file_token(token, request.user)
    if material_id is None:
        raise PermissionDenied
    material = Material.objects.visible_to(request.user).filter(pk=material_id).first()
    if material is None:
        raise PermissionDenied
    extension = material.file.name.rsplit(".", 1)[-1].lower() if material.file else ""
    if extension not in MATERIAL_EXTENSIONS:
        # Blank name, or a type the upload rules never allow (those are stored as ".bin").
        logger.error("Material %s has no servable file", material.pk)
        raise Http404
    try:
        stored = material.file.open("rb")
    except OSError:  # missing, unreadable or storage failure
        logger.error("Stored file unreadable for material %s", material.pk)
        raise Http404 from None
    filename = f"{slugify(material.title) or 'material'}.{extension}"
    response = FileResponse(stored, as_attachment=True, filename=filename)
    response["X-Content-Type-Options"] = "nosniff"
    return response
