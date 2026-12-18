from io import BytesIO
from unicodedata import east_asian_width

import xlsxwriter

from . import config

METRICS = [("total","总点位"), ("passed","已完成"), ("missing","缺项"), ("pending","未打卡"),
           ("mismatch","与效果图不符"), ("rectifying","待整改"), ("missing_total","缺项合计"), ("rate","完成率")]
DETAILS = [("code","编号"),("name","点位名称"),("area_name","区域"),("team_name","施工队"),
           ("status_label","状态"),("score","匹配分"),("round_no","打卡轮次"),("latest_checkin_at","最近打卡时间"),
           ("reasons","验收说明"),("spec","规格"),("material","材料")]
COLORS = {"passed":("#006654","#D4F8EA"), "pending":("#475569","#E9EDF4"), "missing":("#965007","#FFEFCE"),
          "mismatch":("#B31137","#FFE3E9"), "rectifying":("#573FA7","#EDE7FF")}


def width(value):
    return sum(2 if east_asian_width(c) in ("W","F") else 1 for c in str(value))


def render(summary, points):
    stream = BytesIO()
    book = xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas":False, "strings_to_urls":False})
    book.set_properties({"title":summary["project"]["name"], "author":"施工验收 · T05"})
    def style(**kwargs):
        return book.add_format({"font_name":"PingFang SC","font_size":11,"valign":"vcenter",**kwargs})
    banner = style(bg_color="#102D43",font_color="white",bold=True,font_size=15,indent=1)
    caption = style(bg_color="#E3F3F3", font_color="#075A59", indent=1)
    head = style(bg_color="#116D72",font_color="white",bold=True,align="center")
    formats = {}
    for parity, color in enumerate(["#FFFFFF", "#F1F6FA"]):
        for typ in ("text","num","rate"):
            formats[parity,typ] = style(bg_color=color,font_color="#173754",text_wrap=True,
                                       align="left" if typ=="text" else "center",
                                       num_format='0"%"' if typ=="rate" else "General")
    highlights = {key:book.add_format(dict(font_color=fg,bg_color=bg,bold=True))
                  for key,(fg,bg) in COLORS.items()}

    def sheet(title, fields, records, tabcolor):
        ws = book.add_worksheet(title)
        ws.set_tab_color(tabcolor)
        ws.hide_gridlines(2)
        ws.set_landscape()
        ws.fit_to_pages(1,0)
        ws.repeat_rows(0,2)
        ws.freeze_panes(3,1)
        ws.set_footer("&L仅供项目内部施工验收使用 · 严禁外传&R&P / &N")
        ws.merge_range(0,0,0,len(fields)-1,summary["project"]["name"]+"   /   "+title,banner)
        ws.merge_range(1,0,1,len(fields)-1,summary["generated_at"][:16].replace("T"," ")+
                       "   ·   缺项合计 = 未打卡 + 已检缺项    |    完成率 = 已完成 ÷ 总点位",caption)
        for i,h in enumerate((36,24,26)):
            ws.set_row(i,h)
        widths = []
        for col,(field,label) in enumerate(fields):
            ws.write_string(2,col,label,head)
            longest = max([width(label)]+[width(p.get(field) or "") for p in records])
            size = min(66 if field=="reasons" else 38, max(12,longest+5))
            ws.set_column(col,col,size)
            widths.append(size)
            if records and field == "status_label":
                for key,value in config.STATUS.items():
                    ws.conditional_format(3,col,2+len(records),col,dict(type="cell", criteria="==",
                                          value='"'+value+'"', format=highlights[key]))
            if records and field == "rate":
                ws.conditional_format(3,col,2+len(records),col,dict(type="data_bar",bar_color="#74CEB6",
                                      min_type="num",min_value=0,max_type="num",max_value=100))
        for index,row in enumerate(records):
            row_height = 27
            for col,(field,_) in enumerate(fields):
                value = row.get(field)
                if field == "reasons":
                    value = "\n".join(value or [])
                typ = "rate" if field=="rate" else "num" if isinstance(value,(float,int)) else "text"
                ws.write(3+index,col,value,formats[index%2,typ])
                if typ=="text" and value:
                    lines = sum(1+int(width(line)//(widths[col]-3)) for line in value.splitlines())
                    row_height = max(row_height,min(380,lines*18+9))
            ws.set_row(3+index,row_height)
        if records:
            ws.autofilter(2,0,len(records)+2,len(fields)-1)
        else:
            ws.merge_range(3,0,3,len(fields)-1,"暂无记录",caption)
    sheet("进度总览",[("name","项目")]+METRICS+[("issues","需处理")],
          [dict(name=summary["project"]["name"],**summary["stats"],issues=len(summary["issues"]))],"#103554")
    sheet("点位明细",DETAILS,points,"#168C83")
    sheet("问题与整改清单",DETAILS[:9],[p for p in points if p["status"] in ("missing","mismatch","rectifying")],"#D6465C")
    for title, key, label in (("按区域统计","by_area","区域"),("按施工队统计","by_team","施工队")):
        sheet(title,[("name",label)]+METRICS,summary[key],"#168C83")
    book.close()
    return stream.getvalue()
