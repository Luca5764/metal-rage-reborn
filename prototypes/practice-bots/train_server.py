"""Server-local training CLI. No network or external data collection."""
import argparse
import json
from pathlib import Path
from brain_bridge import train, strict_json, Policy, MAX_ROWS

MAX_BYTES = 16 * 1024 * 1024


def train_file(source, destination):
    source, destination = Path(source), Path(destination)
    with source.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("dataset too large")
    lines = raw.decode("utf-8").splitlines()
    if len(lines) > MAX_ROWS:
        raise ValueError("too many records")
    model = train(strict_json(line) for line in lines if line.strip())
    payload = json.dumps(model.document(), sort_keys=True, separators=(",", ":"))
    with destination.open("x", encoding="utf-8", newline="\n") as f:
        f.write(payload + "\n")
    return len(model.document()["rows"])


def load_model(source):
    with Path(source).open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("model too large")
    return Policy.from_document(strict_json(raw.decode("utf-8")))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("approved_aggregates", type=Path)
    p.add_argument("new_policy_file", type=Path)
    args = p.parse_args()
    print("Policy rows:", train_file(args.approved_aggregates, args.new_policy_file))


if __name__ == "__main__":
    main()
