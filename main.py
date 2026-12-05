"""CLI entry point for Kiryana & Wholesale Order Operations:
`python main.py <phone> <message-or-file>`"""
import json, os, sys
from src.shop import db, pipeline


def main():
    if len(sys.argv) < 3:
        sys.exit("Usage: python main.py <whatsapp-phone> <order-text-or-file-path>")
    phone = sys.argv[1]
    arg = sys.argv[2]
    conn = db.connect()
    if conn.execute("SELECT COUNT(*) AS c FROM catalog").fetchone()["c"] == 0 and os.path.isdir("data/seed"):
        conn.close()
        conn = db.seed_from_directory("data/seed", reset=False)
    try:
        if os.path.isfile(arg):
            res = pipeline.process_message(conn, phone, file_path=arg)
        else:
            res = pipeline.process_message(conn, phone, text=" ".join(sys.argv[2:]))
        print(json.dumps(res, indent=2, ensure_ascii=False))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
