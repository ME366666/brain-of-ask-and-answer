"""python -m scripts.configure_key [--replace]"""
import argparse
import getpass
import sys
from backend.app.credentials import local_key, save_key

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if local_key() and not args.replace:
        sys.exit("Already configured. To rotate the key, run with --replace.")
    if not sys.stdin.isatty():
        sys.exit("Run from an interactive Windows terminal.")
    key = getpass.getpass("DeepSeek key (hidden): ").strip()
    if not key.startswith("sk-") or not key.isascii() or len(key) < 16 or not key[3:].isalnum():
        sys.exit("Invalid key format")
    save_key(key)
    print("Key saved for the current Windows account.")
