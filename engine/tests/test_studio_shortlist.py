import json

import pytest

from aos_engine import studio_planner, studio_shortlist


@pytest.mark.parametrize(
    ("request_text", "count", "percent", "exact", "eyes"),
    [
        ("Select the top 150", 150, False, True, False),
        ("Shortlist the best 100 photos", 100, False, True, False),
        ("Choose the best 100 photos from this shoot", 100, False, True, False),
        ("Cull this wedding down to 100 photos", 100, False, True, False),
        ("Show me my best 40 photos", 40, False, True, False),
        ("Give me 1 photo from this shoot", 1, False, True, False),
        ("Please keep up to 20% with variety.", 20, True, False, False),
        ("Give me 125 photos with variety, skip closed eyes", 125, False, False, True),
        ("Can you make a 100-photo shortlist?", 100, False, True, False),
        ("Pick the best 25 percent without blinks", 25, True, True, True),
        ("Top 1,200", 1200, False, True, False),
        ("Narrow this down to 80", 80, False, True, False),
    ],
)
def test_specific_size_is_a_local_preview(request_text, count, percent, exact, eyes):
    response = studio_planner.plan({"prompt": request_text, "consent": True})
    assert json.loads(response["plan"]) == {
        "intent": "shortlistPreview",
        "scope": "shoot",
        "count": count,
        "percent": percent,
        "exact": exact,
        "spread": False,
        "avoidBlinks": eyes,
    }


@pytest.mark.parametrize(
    "request_text",
    [
        "Shortlist the best 40 from the reception",
        "Choose 30 photos of the bride",
        "Select the top 10 and export",
        "Cull this down to 30 or 40 photos",
        "Choose exactly 28 photos with variety",
        "Shortlist 25 of my flagged photos",
        "Shortlist 0",
        "Choose the best 110%",
        "Shortlist 4.5",
        "Shortlist 2 people in each group",
        "Select the top 200 except the dance floor",
    ],
)
def test_shortlist_never_assumes_the_whole_shoot(request_text):
    assert (
        json.loads(studio_planner.plan({"prompt": request_text})["plan"])["intent"]
        == "help"
    )


@pytest.mark.parametrize(
    "request_text",
    [
        "Use version 2 on my shortlist",
        "Give me a 40-photo story",
        "Build a 40-photo story",
        "Export my shortlist with 2 pixel borders",
        "Make it 2 stops brighter",
        "Shortlist",
        "Check 20 photos for white balance",
        "Show me version 2",
        "Make 2 copies",
        "Give me a 4x5 crop",
    ],
)
def test_other_photo_workflows_stay_separate(request_text):
    assert studio_shortlist.command(request_text) is None


@pytest.mark.parametrize(
    "prompt",
    [
        "Shortlist 100 photos across the day",
        "Choose the best 40 spread throughout the day",
        "Make a 50-photo shortlist spread across the shoot",
        "Keep 20% from the whole day without blinks",
    ],
)
def test_request_timeline(prompt):
    p = json.loads(studio_planner.plan({"prompt": prompt})["plan"])
    assert p["intent"] == "shortlistPreview" and p["spread"] and p["exact"]


@pytest.mark.parametrize(
    "text",
    [
        "Cull the reception",
        "Cull these",
        "Cull the bride getting ready",
        "Cull this scene",
        "Pick the best sunset shots",
        "Choose the best photos except the speeches",
        "Cull this shoot and delete the rest",
        "Cull our ceremony photos",
    ],
)
def test_never_expand_unspecified_or_partial_cull(text):
    plan = json.loads(studio_planner.plan({"prompt": text})["plan"])
    assert plan["intent"] == "help"


@pytest.mark.parametrize(
    "text",
    [
        "Cull this shoot",
        "Please cull this wedding",
        "Re-cull my entire gallery",
        "Choose the best photos from this shoot",
    ],
)
def test_whole_shoot_cull_stays_local(text):
    plan = json.loads(studio_planner.plan({"prompt": text, "consent": True})["plan"])
    assert plan == {"intent": "cull", "scope": "shoot"}


@pytest.mark.parametrize(
    "prompt",
    ["Cull to 723", "Give me 723", "Give me 723 photos", "Cull this shoot to 723"],
)
def test_plain_delivery_count(prompt):
    plan = json.loads(studio_planner.plan({"prompt": prompt})["plan"])
    assert plan["intent"] == "shortlistPreview" and plan["exact"]
    assert plan["count"] == 723 and not plan["percent"]


@pytest.mark.parametrize(
    "prompt",
    [
        "How many photos should I keep?",
        "Suggest a shortlist size",
        "Recommend a cull target for this shoot",
    ],
)
def test_suggest_size_is_an_unresolved_preview(prompt):
    plan = json.loads(studio_planner.plan({"prompt": prompt})["plan"])
    assert plan["intent"] == "shortlistPreview" and plan["suggested"]
    assert plan["count"] == 0 and plan["scope"] == "shoot" and plan["exact"]


def test_size_never_widens_a_subset_and_rounds_half_up():
    from aos_engine.shortlist import percent_count

    assert (
        studio_shortlist.command("How many photos should I keep from the dance floor?")
        is None
    )
    assert (
        studio_shortlist.command("Cull to 723 photos from the ceremony")["intent"]
        == "help"
    )
    assert studio_shortlist.command("Give me " + "1" * 5000)["intent"] == "help"
    assert percent_count(1210, 25) == 303
    assert percent_count(3, 1) == 1
    assert percent_count(0, 25) == 0
    assert percent_count(1210, 100) == 1210
    for invalid in (0, 101, True, 3.6):
        with pytest.raises(ValueError):
            percent_count(10, invalid)


@pytest.mark.parametrize(
    "text,source,count",
    [
        ("Give me 723 and keep my five stars", "stars", 723),
        ("Cull to 25% across the day, including my 5-star photos", "stars", 25),
        ("Shortlist 50 including my saved story", "story", 50),
        ("Give me 100 photos and protect my story", "story", 100),
        ("Cull to 10 and keep DSC0025.ARW and _003.Cr3", "files", 10),
    ],
)
def test_inclusions_are_local_and_explicit(text, source, count):
    plan = json.loads(studio_planner.plan({"prompt": text, "consent": True})["plan"])
    assert plan["intent"] == "shortlistPreview" and plan["scope"] == "shoot"
    assert plan["count"] == count and plan["mustKeep"]["source"] == source
    if source == "files":
        assert plan["mustKeep"]["photos"] == ["dsc0025.arw", "_003.cr3"]
    if "%" in text:
        assert plan["percent"] and plan["spread"]


@pytest.mark.parametrize(
    "text",
    [
        "Shortlist 20 from the reception including my story",
        "Cull to 20 and keep my five stars and export",
        "Shortlist 15 including my story and delete the rest",
        "Shortlist 25 including a.arw, A.ARW",
        "Shortlist 25 and keep ../book.CR3",
        "Shortlist 30 with 5 stars",
        "Cull to 40 and keep the rest",
    ],
)
def test_inclusions_never_widen_or_chain(text):
    plan = json.loads(studio_planner.plan({"prompt": text})["plan"])
    assert plan["intent"] == "help"


def test_subject_aware_count_does_not_change_story_length():
    for text in ["Cull to 781 photos that tell the story", "Shortlist 781 using Story mode"]:
        result = json.loads(studio_planner.plan({"prompt": text, "consent": False})["plan"])
        assert result["count"] == 781 and result["story"] and result["exact"]
        assert result["scope"] == "shoot" and not result["spread"]
    assert studio_shortlist.command("Build a 40-photo story") is None
    assert studio_shortlist.command("Shortlist 90 with variety using story mode")["intent"] == "help"
    assert studio_shortlist.command("Cull to 25% using story mode and keep my five stars")["mustKeep"] == {"source":"stars"}
    assert studio_shortlist.command("Cull to 80 from the reception using story mode")["intent"] == "help"
