"""Short-lived, per-user download links for material files.

A link is a signed token naming one material and one user. The file view still checks the
user's access when the link is opened, so a token never outlives an enrolment.
"""

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.core import signing

from .models import Material

SALT = "courses.material-file"


def make_file_token(material: Material, user: AbstractBaseUser) -> str:
    return signing.dumps({"m": material.pk, "u": user.pk}, salt=SALT, compress=True)


def read_file_token(token: str, user: AbstractBaseUser) -> int | None:
    """The material id if the token is genuine, fresh and made for `user`; otherwise None."""
    try:
        data = signing.loads(token, salt=SALT, max_age=settings.MATERIAL_URL_MAX_AGE)
    except signing.BadSignature:  # includes SignatureExpired
        return None
    if not isinstance(data, dict) or data.get("u") != user.pk:
        return None
    material_id = data.get("m")
    return material_id if isinstance(material_id, int) else None
