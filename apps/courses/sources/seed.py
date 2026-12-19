"""Invented course data for the demo. Every name here is a placeholder.

When the real Polis building, room and programme names arrive, change BUILDINGS and
PROGRAMMES here and start from an empty demo database: rows are matched by these names."""

import random

from apps.courses.models import Source

from .base import AnnouncementData, CourseData, MaterialData

SEED = "polis-demo"  # every random choice derives from it, so each run makes the same data

# building name -> (room code, floor, capacity)
BUILDINGS: dict[str, list[tuple[str, int, int]]] = {
    "Building A (demo)": [
        ("A101", 1, 40), ("A102", 1, 40), ("A103", 1, 30), ("A104", 1, 120),
        ("A201", 2, 30), ("A202", 2, 30), ("A203", 2, 60), ("A204", 2, 25),
    ],
    "Building B (demo)": [
        ("B101", 1, 60), ("B102", 1, 40), ("B103", 1, 30), ("B104", 1, 90),
        ("B201", 2, 25), ("B202", 2, 30), ("B203", 2, 40),
    ],
}  # fmt: skip

# (name, faculty, year, [(course code, course title)])
PROGRAMMES: list[tuple[str, str, int, list[tuple[str, str]]]] = [
    (
        "Computer Science (demo)",
        "Faculty of IT (demo)",
        2,
        [
            ("CS201", "Algorithms and Data Structures"),
            ("CS202", "Databases"),
            ("CS203", "Computer Networks"),
            ("CS204", "Web Development"),
        ],
    ),
    (
        "Architecture (demo)",
        "Faculty of Architecture (demo)",
        1,
        [
            ("AR101", "Design Studio"),
            ("AR102", "History of Architecture"),
            ("AR103", "Building Materials"),
            ("AR104", "Technical Drawing"),
        ],
    ),
    (
        "Business Administration (demo)",
        "Faculty of Economics (demo)",
        3,
        [
            ("BA301", "Strategic Management"),
            ("BA302", "Corporate Finance"),
            ("BA303", "Marketing Research"),
            ("BA304", "Business Law"),
        ],
    ),
]

ANNOUNCEMENTS = [
    ("Welcome", "Welcome to the course. The first materials are online."),
    ("Project topics", "Project topics will be discussed in next week's class."),
]


def tiny_pdf(text: str) -> bytes:
    """A one-page PDF with one line of text (`text` must be ASCII without parentheses)."""
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    pdf += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(pdf)


class SeedSource:
    name = Source.SEED

    def __init__(self, semester: int, professor_emails: dict[str, str]) -> None:
        self.semester = semester
        self.professor_emails = professor_emails  # course code -> email

    def list_courses(self) -> list[CourseData]:
        return [
            CourseData(
                external_id=f"seed:{code}",
                code=code,
                title=title,
                programme_name=name,
                programme_year=year,
                semester=self.semester,
                professor_email=self.professor_emails[code],
            )
            for name, _faculty, year, courses in PROGRAMMES
            for code, title in courses
        ]

    def list_materials(self, course: CourseData) -> list[MaterialData]:
        return [
            MaterialData(
                external_id=f"{course.external_id}:material:{number}",
                title=f"{course.title}: lecture {number}",
                filename=f"lecture-{number}.pdf",
                content=tiny_pdf(f"{course.code} lecture {number}. Demo material."),
                uploaded_by_email=course.professor_email,
            )
            for number in (1, 2)
        ]

    def list_announcements(self, course: CourseData) -> list[AnnouncementData]:
        rng = random.Random(f"{SEED}:announcements:{course.code}")  # noqa: S311  # nosec B311
        return [
            AnnouncementData(
                external_id=f"{course.external_id}:announcement:{number}",
                title=title,
                body=body,
                author_email=course.professor_email,
            )
            for number, (title, body) in enumerate(ANNOUNCEMENTS[: rng.randint(1, 2)], start=1)
        ]
