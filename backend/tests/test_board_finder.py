from app.domain import Job
from app.services.board_finder import find_board, slug_guesses
from app.sources.base import NotFound


def test_name_guesses():
    assert slug_guesses("General Atomics Inc.")[:2] == ["generalatomics", "general-atomics"]
    assert "generalatomicsinc" in slug_guesses("General Atomics Inc.")
    assert slug_guesses("AT&T") == ["atandt", "at-and-t"]


def _board(*titles):
    return [Job(source="x", board="b", company="c", ext_id=str(i), title=t, url="u") for i, t in enumerate(titles)]


def test_a_board_counts_only_when_it_lists_the_same_job():
    boards = {("greenhouse", "verkada"): _board("Account Executive"),  # a namesake: none of the same jobs
              ("ashby", "verkada"): _board("Backend Engineer (Intercom)", "Designer")}
    calls = []

    def fetch(source, entry):
        calls.append((source, entry["slug"]))
        if (source, entry["slug"]) not in boards:
            raise NotFound(entry["slug"])
        return boards[(source, entry["slug"])]

    assert find_board("Verkada", ["Backend Engineer (Intercom)"], fetch) == ("ashby", "verkada")
    assert ("greenhouse", "verkada") in calls  # tried, rejected: no matching job
    assert find_board("Verkada", ["Staff Pilot"], fetch) is None
    assert find_board("Nobody", ["Engineer"], fetch) is None
