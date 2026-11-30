"""Writes a point's lesson again and replaces the saved one. Makes a paid AI call.

    python -m app.rewrite_lesson numbers-two-systems

The old lesson stays in the database. Nothing changes unless the new lesson is written and accepted.
"""
import argparse
import json

from app import grammar
from app.db import connect, init_db
from app.llm import LLMError

RETIRED = {"verdict": "drop", "problem": "written for a lesson that was replaced"}


def rewrite(conn, point_id):
    """Writes the new lesson, then sets aside the old one and the practice items not answered yet,
    which were written from what the point said before."""
    point = grammar.get_point(point_id)
    with grammar.lock_for(point_id):
        new = grammar.generate(conn, point, grammar.LESSON)
        conn.execute("UPDATE grammar_explanations SET style = 'replaced' WHERE point_id = ? AND style = ? AND id != ?",
                     (point_id, grammar.LESSON, new["id"]))
        conn.execute(
            """UPDATE grammar_items SET checked = ? WHERE point_id = ?
               AND id NOT IN (SELECT item_id FROM grammar_attempts WHERE item_id IS NOT NULL)""",
            (json.dumps(RETIRED), point_id))
        conn.commit()


def main():
    parser = argparse.ArgumentParser(description="Write grammar lessons again. Makes paid AI calls.")
    parser.add_argument("points", nargs="+", help="grammar point ids, as in the lesson's address")
    parser.add_argument("--db", help="database path (default: GONGBU_DB or gongbu.db)")
    args = parser.parse_args()
    conn = connect(args.db)
    init_db(conn)
    failed = False
    for point_id in args.points:
        print(f"Writing {point_id}...", flush=True)
        try:
            rewrite(conn, point_id)
            print(f"Replaced the lesson for {point_id}.")
        except (grammar.GrammarError, LLMError) as e:
            failed = True
            print(f"Kept the old lesson for {point_id}: {e}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
