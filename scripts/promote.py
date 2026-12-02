"""Update only the image digest in the public GitOps values file."""

import argparse
from pathlib import Path
import re

VALUES = Path(__file__).resolve().parents[1] / "gitops/workload/values.yaml"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("digest", help="The sha256 digest from the approved lab image")
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", args.digest):
        parser.error("Expected a complete lowercase sha256 image digest")
    content = VALUES.read_text()
    content, replacements = re.subn(
        r'^imageDigest: "(?:sha256:[0-9a-f]{64})?"$', f'imageDigest: "{args.digest}"', content,
        flags=re.MULTILINE,
    )
    if replacements != 1:
        parser.error("Expected exactly one imageDigest in values.yaml")
    VALUES.write_text(content)


if __name__ == "__main__":
    main()
