"""Optional YouTube Analytics pull and compact picker-learning summaries."""

from __future__ import annotations


from db import connect, init_db


def performance_summary(db_path: str | None = None) -> dict[str, dict[str, float]]:
    """Return average performance grouped by clip length and hook presence."""
    init_db(db_path)
    with connect(db_path) as connection:
        rows = connection.execute(
            """SELECT c.end_seconds - c.start_seconds AS length,
                      CASE WHEN c.hook_text != '' THEN 'hook' ELSE 'no_hook' END AS hook,
                      AVG(m.views) AS views, AVG(m.likes) AS likes
               FROM metrics m
               JOIN uploads u ON u.video_id = m.video_id
               JOIN clips c ON c.id = u.clip_id
               GROUP BY length, hook"""
        ).fetchall()
    return {
        f"{row['length']:.0f}s_{row['hook']}": {
            "views": float(row["views"] or 0),
            "likes": float(row["likes"] or 0),
        }
        for row in rows
    }
