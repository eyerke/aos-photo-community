"""Sign a standalone macOS Shortcut that returns the status helper's JSON."""
import argparse
import plistlib
import subprocess
import tempfile
from pathlib import Path


def workflow():
    return {
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowTypes": [],
        "WFWorkflowInputContentItemClasses": [],
        "WFWorkflowImportQuestions": [],
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 463140863, "WFWorkflowIconGlyphNumber": 59643},
        "WFWorkflowActions": [{
            "WFWorkflowActionIdentifier": "is.workflow.actions.runshellscript",
            "WFWorkflowActionParameters": {
                "WFShell": "/bin/sh",
                "WFShellScript": Path(__file__).with_name("shortcut-status.sh").read_text(),
                "WFInput": "",
            },
        }],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New .shortcut file")
    args = parser.parse_args()
    if args.output.suffix != ".shortcut" or args.output.exists():
        parser.error("Choose a new .shortcut file.")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / args.output.name
        source.write_bytes(plistlib.dumps(workflow(), fmt=plistlib.FMT_BINARY))
        subprocess.run(["/usr/bin/shortcuts", "sign", "--mode", "anyone", "--input",
                        source, "--output", args.output], check=True, timeout=90)
