"""Fictional room layout with one consented speaker seat and one protected observer."""


def seed(conn):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO defenses VALUES('DEF-M02','South room B','2026-12-12T09:00:00+08:00',"
                    "'2026-12-12T10:00:00+08:00') ON CONFLICT DO NOTHING")
        cur.executemany("INSERT INTO cameras VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",[
            ("CAM-F","DEF-M02","BODY-04","front"),("CAM-S","DEF-M02","BODY-18","side"),
        ])
        cur.executemany("INSERT INTO seats VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",[
            ("DEF-M02","SEAT-P","speaker",.25,.25,.38,.42),
            ("DEF-M02","SEAT-X","no_record",.69,.21,.82,.58),
        ])
