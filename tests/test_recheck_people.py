from annotation.recheck_people import compare, correct, group_views, refine


def test_votes_are_from_different_views():
    box = [10, 20, 30, 60, .9]
    clusters = group_views(dict(tile=[box, box], flip=[box], small=[[90, 20, 100, 60, .3]]))
    assert clusters[0]["n"] == 2
    match, extra = compare([{"xyxy": box[:4]}, {"xyxy": box[:4]}], clusters)
    assert len(match) == 1 and extra == [1]


def test_agreeing_views_move_one_edge():
    r = dict(n=3, mean=.6, iou=.83, rect0=[1, 1, 51, 101], rect=[1, 1, 61, 101],
             votes={k:[1,1,61,101,.6] for k in "abc"})
    assert refine(r) == r["rect"]
    assert refine(dict(r,n=2)) == r["rect0"]


def test_keep_separate_people_and_skip_nested_proposals():
    ai = [{"xyxy":[0, 0, 50, 150]}, {"xyxy":[1, 0, 50, 140]}]
    rows = {i: dict(rect0=a["xyxy"], n=0) for i,a in enumerate(ai)}
    edits = dict(drop={"1":"duplicate"}, replace={}, add=[[0, 0, 50, 30], [45, 10, 80, 145]])
    boxes, actions = correct(ai,rows,edits)
    assert boxes == [[0, 0, 50, 150], [45, 10, 80, 145]]
    assert [a["op"] for a in actions] == ["keep", "duplicate", "add"]
    assert ai[1]["xyxy"] == [1, 0, 50, 140]
