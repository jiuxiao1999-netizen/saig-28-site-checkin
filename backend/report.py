from collections import Counter

from . import config, db

ISSUES = ("rectifying", "missing", "mismatch")


def stats(points):
    counts = Counter(p["status"] for p in points)
    total = sum(counts.values())
    by_status = {key: counts[key] for key in config.STATUS}
    return dict(total=total, **by_status, by_status=by_status,
                missing_total=counts["pending"]+counts["missing"],
                rate=(200*counts["passed"]+total)//(2*total) if total else 0)


def grouped(points, group):
    if group not in ("area","team","status"):
        raise ValueError("请按区域、施工队或状态分组")
    groups = {}
    if group == "status":
        groups = {(key, name): [] for key,name in config.STATUS.items()}
    for point in points:
        pair = ((point["status"],config.STATUS[point["status"]]) if group == "status"
                else (point[group+"_id"], point[group+"_name"]))
        groups.setdefault(pair, []).append(point)
    rows = []
    for (key, name), values in groups.items():
        row = dict(key=key, name=name, **stats(values))
        row.pop("by_status")
        rows.append(row)
    return rows


def summary(project, points):
    issues = []
    fields = ("code","name","area_name","team_name","status","status_label","reasons",
              "photo_url","diff_url","latest_checkin_at")
    for p in points:
        if p["status"] in ISSUES:
            issues.append(dict(point_id=p["id"], **{key: p.get(key) for key in fields}))
    area, team = grouped(points, "area"), grouped(points, "team")
    s = stats(points)
    timestamp = config.now()
    lines = [f"【{project['name']}】施工验收进度", timestamp[:16].replace("T", " "),
             f"完成 {s['passed']}/{s['total']} 个点位（{s['rate']}%）",
             f"缺项 {s['missing_total']}（未打卡 {s['pending']}，已检缺项 {s['missing']}），不符 {s['mismatch']}，待整改 {s['rectifying']}",
             "各区域进度"]
    lines.extend(f"· {r['name']} {r['passed']}/{r['total']}（{r['rate']}%）" for r in area)
    lines.append(f"需处理 {len(issues)} 处")
    for issue in issues:
        reason = issue["reasons"][0] if issue["reasons"] else issue["status_label"]
        lines.append(f"· {issue['code']} {issue['name']} | {issue['team_name']} | {issue['status_label']}，{reason}")
    if s["pending"]:
        lines.append("待打卡 " + "、".join(p["code"] for p in points if p["status"] == "pending"))
    lines.append(config.WATERMARK)
    return dict(generated_at=timestamp, project={"id": project["id"], "name":project["name"]},
                stats=s, by_area=area, by_team=team, issues=issues, wechat_text="\n".join(lines))


def snapshot(conn, pid):
    project = db.project(conn, pid)
    points = db.points(conn, pid, report=True)
    return summary(project, points), points
