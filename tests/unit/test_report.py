import pytest

from backend import report, config


def test_no_points():
    result = report.stats([])
    assert result["total"]==result["missing_total"]==result["rate"]==0
    assert set(result["by_status"])==set(config.STATUS)
    assert report.grouped([],"area")==[]
    assert "0/0" in report.summary(dict(id="empty",name="空场"),[])["wechat_text"]


@pytest.mark.parametrize("passed,total,rate",[(1,8,13),(3,8,38),(1,3,33),(2,3,67),(9,9,100),(0,9,0)])
def test_round_half_up(passed,total,rate):
    assert report.stats([dict(status="passed" if i<passed else "pending") for i in range(total)])["rate"]==rate


@pytest.mark.parametrize("group",["area","team","status"])
def test_status_aggregate(client,submit,group):
    for index,case in enumerate(("pass","empty","hue","blurry_dark"),1):
        submit(case,f"bagong-26-P{index:02d}")
    client.post("/api/points/bagong-26-P04/rectify",json=dict(actor="负责人",reason="重拍")).raise_for_status()
    values = client.get("/api/stats",params=dict(project_id="bagong-26",group_by=group)).json()
    assert values["group_by"]==group
    expected = dict(pending=6,passed=1,missing=1,mismatch=1,rectifying=1)
    stats = dict(total=10,**expected,rate=10,missing_total=7,by_status=expected)
    assert values["stats"]==stats
    for key in ["total","missing_total",*expected]:
        assert sum(r[key] for r in values["rows"])==stats[key]
    summary = client.get("/api/report/summary?project_id=bagong-26").json()
    if group!="status":
        assert summary["by_"+group]==values["rows"]
    assert summary["stats"]==stats
    assert {i["code"] for i in summary["issues"]}=={"P02","P03","P04"}
    text = summary["wechat_text"]
    assert all(s in text for s in ["需处理 3","10%","P02","P03","P04","舞台区","签到入口区",
                                  summary["project"]["name"],summary["generated_at"][11:16]])
