"""The daily review: one run that mixes the practice pages until today's goal is reached."""
from app import dashboard, practice
from app.sentences import NotReady, require_learned

# Words come up most. Sentences come up least, because new ones need a paid AI call.
PATTERN = ("words", "words", "meanings", "words", "grammar", "sentences")


def ready_for_sentences(conn):
    try:
        require_learned(conn)
    except NotReady:
        return False
    return True


def plan(conn):
    """The activities in the order they repeat, leaving out the ones with nothing to practice."""
    has_words = conn.execute("SELECT 1 FROM learned LIMIT 1").fetchone() is not None
    available = {"words": has_words, "meanings": has_words, "grammar": bool(practice.point_stats(conn)),
                 "sentences": ready_for_sentences(conn)}
    return [activity for activity in PATTERN if available[activity]]


def daily(conn, tz_minutes=0, now=None):
    return {"goal": dashboard.goal_progress(conn, tz_minutes, now), "plan": plan(conn)}
