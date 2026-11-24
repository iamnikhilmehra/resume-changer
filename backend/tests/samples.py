"""The sample resume from docs/project-guide.md, with real ids."""

import copy
import uuid


def uid(name: str) -> str:
    """A readable stand-in for a UUID: the same name always gives the same id."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


SAMPLE = {
    "schema_version": 1,
    "basics": {
        "full_name": "Asha Rao",
        "headline": "Backend Developer",
        "email": "asha@example.com",
        "phone": None,
        "location": "Pune, India",
        "links": [{"id": uid("l1"), "label": "GitHub", "url": "https://github.com/example"}],
    },
    "sections": [
        {
            "id": uid("s1"),
            "type": "summary",
            "title": "Summary",
            "hidden": False,
            "text": "Backend developer with three years of experience in **Python** services.",
        },
        {
            "id": uid("s2"),
            "type": "experience",
            "title": "Experience",
            "hidden": False,
            "entries": [
                {
                    "id": uid("e1"),
                    "hidden": False,
                    "title": "Software Engineer",
                    "organization": "Brightpath Systems",
                    "location": "Pune",
                    "start_date": "2023-07",
                    "end_date": None,
                    "is_current": True,
                    "date_text": None,
                    "url": None,
                    "note": None,
                    "bullets": [
                        {
                            "id": uid("b1"),
                            "text": "Built the order service in **FastAPI**, handling 2M requests a day",
                            "hidden": False,
                        },
                        {"id": uid("b2"), "text": "Worked on database performance", "hidden": False},
                        {"id": uid("b3"), "text": "Organised the team's weekly demo", "hidden": False},
                    ],
                }
            ],
        },
        {
            "id": uid("s3"),
            "type": "skills",
            "title": "Skills",
            "hidden": False,
            "groups": [{"id": uid("k1"), "name": "Languages", "skills": ["Python", "SQL"], "hidden": False}],
        },
    ],
}


def sample() -> dict:
    return copy.deepcopy(SAMPLE)
