"""The CourseSource interface. Rows are identified by `external_id` within one source."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class CourseData:
    external_id: str
    code: str
    title: str
    programme_name: str
    programme_year: int
    semester: int
    professor_email: str


@dataclass(frozen=True)
class MaterialData:
    external_id: str
    title: str
    filename: str  # only its extension is kept; the stored name is random
    content: bytes | None  # None: the file is already stored here
    uploaded_by_email: str


@dataclass(frozen=True)
class AnnouncementData:
    external_id: str
    title: str
    body: str
    author_email: str


class CourseSource(Protocol):
    name: str  # a Source value

    def list_courses(self) -> list[CourseData]: ...

    def list_materials(self, course: CourseData) -> list[MaterialData]: ...

    def list_announcements(self, course: CourseData) -> list[AnnouncementData]: ...
