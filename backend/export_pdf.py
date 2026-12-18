"""A4 portrait at 150 dpi, with two annotated evidence panels per appendix page."""
from io import BytesIO

from PIL import Image, ImageDraw

from . import config, privacy

NAVY, TEAL, INK, GRAY, RED = "#103046", "#087B73", "#1C3545", "#536B7D", "#BE2047"
SIZE = (1240,1754)


def label(draw, x, y, value, size, width, color=INK):
    draw.text((x,y),privacy.fit_text(value,size,width),font=privacy.font(size),fill=color,anchor="lm")


def page(title, summary, number):
    canvas = Image.new("RGB", SIZE, "white")
    d = ImageDraw.Draw(canvas)
    d.rectangle((0,0,1240,14),fill=TEAL)
    label(d,60,65,"蜂鸟创意    /    现场施工验收     •     T05",24,650,TEAL)
    label(d,908,65,summary["generated_at"][:16].replace("T"," "),24,270,GRAY)
    label(d,60,138,title,42,1120,NAVY)
    d.line((60,1664,1180,1664),fill="#CFDDE6",width=2)
    label(d,60,1701,config.WATERMARK,22,900,GRAY)
    label(d,1080,1701,f"{number:02d}",24,90,TEAL)
    return canvas,d


def table(d,x,title,rows):
    label(d,x,471,title,29,520,NAVY)
    for i,row in enumerate([None]+rows[:7]):
        y = 510 + 57*i
        d.rectangle((x,y,x+544,y+55),fill=NAVY if i==0 else ("#EDF4F7" if i%2 else "#F6FAFA"))
        cells = (["分组","完成/总数","缺项","完成率"] if not row else
                 [row["name"],f"{row['passed']}/{row['total']}",row["missing_total"],f"{row['rate']}%"])
        for j,(offset,width) in enumerate(((12,212),(232,115),(357,70),(437,102))):
            label(d,x+offset,y+28,cells[j],21,width,"white" if i==0 else INK)


def cover(summary):
    image,d = page(summary["project"]["name"],summary,1)
    s = summary["stats"]
    for i,(name,value) in enumerate([("完成率",f"{s['rate']}%"),("已完成 / 总点位",f"{s['passed']} / {s['total']}"),
                                     ("缺项合计",s["missing_total"]),("需处理",len(summary["issues"]))]):
        x = 60+284*i
        d.rounded_rectangle((x,209,x+268,351),radius=16,fill=NAVY if i==0 else "#EAF4F5")
        label(d,x+20,245,name,22,237,"white" if i==0 else INK)
        label(d,x+20,307,value,43,235,"white" if i==0 else RED if i==3 else TEAL)
    label(d,60,393,f"未打卡 {s['pending']}   /   已检缺项 {s['missing']}   /   与效果图不符 {s['mismatch']}   /   待整改 {s['rectifying']}",24,1120,GRAY)
    table(d,60,"区域进度",summary["by_area"])
    table(d,636,"施工队进度",summary["by_team"])
    label(d,60,1034,"问题与整改摘要",30,1100,NAVY)
    if not summary["issues"]:
        label(d,60,1118,"暂无已检出的问题，未打卡点位仍需现场验收。",24,1050,TEAL)
    for i,item in enumerate(summary["issues"][:5]):
        y = 1100+i*98
        label(d,60,y,item["code"]+"   "+item["name"],25,505,INK)
        label(d,580,y,item["team_name"],23,340,GRAY)
        label(d,950,y,item["status_label"],23,230,RED)
        label(d,60,y+39,(item["reasons"] or ["待复核"])[0],21,1100,GRAY)
    if len(summary["issues"]) > 5 or max(len(summary[k]) for k in ("by_area","by_team")) > 7:
        label(d,60,1612,"本页为摘要，完整分组与问题清单见配套 Excel。",21,1100,GRAY)
    return image


def render(summary, points):
    pages = [cover(summary)]
    evidence = sorted((p for p in points if p.get("diff_url")),key=lambda p:p["status"]=="passed")
    for i in range(0,len(evidence),2):
        image,d = page("点位验收对照   /   "+summary["project"]["name"],summary,len(pages)+1)
        for j,p in enumerate(evidence[i:i+2]):
            y = 204+725*j
            label(d,60,y,f"{p['code']}   {p['name']}   ·   {p['area_name']}   ·   第 {p['round_no']} 轮",23,860,NAVY)
            label(d,970,y,p["status_label"],22,210,TEAL if p["status"]=="passed" else RED)
            file = privacy.path("diff",p["diff_url"].rsplit("/",1)[-1])
            with Image.open(file) as diff:
                image.paste(diff.resize((1088,646),Image.Resampling.LANCZOS),(76,y+30))
        pages.append(image)
    output = BytesIO()
    pages[0].save(output,"PDF",resolution=150,save_all=True,append_images=pages[1:],quality=92,
                  title=summary["project"]["name"],author="蜂鸟创意")
    return output.getvalue()
