"""The Region of the chapter, declared once and imported by app.py and deploy.py.

    COP404_REGION=us-west-2 uv run deploy.py    # deploy somewhere other than us-east-1

Only COP404_REGION moves the deploy off us-east-1. AWS_REGION and CDK_DEFAULT_REGION
are not used for targeting, because credential helpers and the CDK CLI set them. When
they disagree with the target, resolve() prints a note and keeps the target.
"""

from __future__ import annotations

import os
import sys

# Where the stacks of this chapter live.
CHAPTER_REGION = "us-east-1"

# Regions that have both DevOps Agent and AgentCore.
SUPPORTED_REGIONS = {"us-east-1", "us-west-2"}


def resolve() -> str:
    """Return the Region to deploy to, or exit if COP404_REGION names an unsupported one."""
    region = os.environ.get("COP404_REGION") or CHAPTER_REGION

    if region not in SUPPORTED_REGIONS:
        raise SystemExit(
            f"COP404_REGION={region!r} is not supported by this chapter.\n"
            f"  DevOps Agent and AgentCore must both be present; known good: "
            f"{sorted(SUPPORTED_REGIONS)}"
        )

    ambient = os.environ.get("CDK_DEFAULT_REGION") or os.environ.get("AWS_REGION")
    if ambient and ambient != region:
        print(
            f"  note: AWS_REGION/CDK_DEFAULT_REGION is {ambient}, but deploying to "
            f"{region}.\n"
            f"        set COP404_REGION={ambient} if you really meant {ambient}.",
            file=sys.stderr,
        )
    return region


def warn_if_not_chapter_region(region: str) -> None:
    """Warn that a deploy outside CHAPTER_REGION creates a second, separate set of stacks."""
    if region == CHAPTER_REGION:
        return
    print(
        f"\n  !! deploying to {region}, but this chapter's live stacks are in "
        f"{CHAPTER_REGION}.\n"
        f"  !! this creates a SEPARATE set of stacks; it does not update the ones you\n"
        f"  !! already have. Agent Space names collide across Regions in the console.\n",
        file=sys.stderr,
    )
