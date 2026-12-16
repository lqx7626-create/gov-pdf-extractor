"""Additional field templates and typed value conversions."""
from datetime import date
from decimal import Decimal, InvalidOperation
from graphlib import TopologicalSorter, CycleError
import regex


def ordered(rules):
    mapping={r.field:r for r in rules}
    if len(mapping)!=len(rules):
        raise ValueError("duplicate field")
    deps={}
    for key,r in mapping.items():
        anchor=r.locate.anchor
        if anchor and anchor not in mapping:
            raise ValueError("missing anchor")
        deps[key]=[anchor] if anchor else []
    try:
        return [mapping[key] for key in TopologicalSorter(deps).static_order()]
    except CycleError as e:
        raise ValueError("anchor cycle") from e


def extra(key,mark,marks,meta,src,ratio):
    page=mark.page
    a,b,c,d=mark.bbox
    dtype=meta["type"]
    sample=dict(page=page,region=mark.bbox)
    multi=dtype=="list" or "\n" in mark.text
    margin=.009 if multi else .013
    loc=dict(page=page,region=[max(0,a-.09),max(0,b-margin),min(1,c+.12),min(1,d+margin)])
    refs={"subtitle":["main_title"],"recipient":["subtitle","main_title"],
          "signing_agency":["issue_date"],"header_agency":["doc_number"],
          "attachments":["recipient"],"print_date":["cc"],"cc":["issue_date"]}
    for ref in refs.get(key,[]):
        other=marks.get(ref)
        if other and other.page==page and (other.bbox[3]<=b or other.bbox[1]>=d):
            loc.update(anchor=ref,relation="above" if other.bbox[1]>=d else "below")
            break
    label=""
    first="".join(mark.text.splitlines()[0].split())
    for sep in ("：",":"):
        head,found,_=first.partition(sep)
        if found and 0<len(head)<=20 and (key.startswith("custom_") or key in
                ("attachments","cc","issuing_agency","print_date","recipient")):
            if key!="recipient" or head=="主送":
                label=head
            break
    conditions=[]
    if key in ("header_agency","subtitle"):
        conditions.append(dict(type="font_size_ratio",value=round(min(9,ratio*.93),2)))
        if abs(src["bbox"][0]+src["bbox"][2]-1)<.16:
            conditions.append(dict(type="centered",value=.08))
    if key in ("cc","attachments") and label:
        loc["region"][1]=max(0,b-.025)
    if key=="print_date":
        conditions.append(dict(type="regex",value=r"\d{4}年\d{1,2}月\d{1,2}日"))
    return dict(field=key,field_name=meta["name"],data_type=dtype,
                description=meta["description"],sample=sample,locate=loc,size_ratio=ratio,
                match=conditions,select="first",merge="bbox_neighbor" if multi else "same_line",
                gap=.022,max_lines=10,prefix=label,post=["trim","typed_value"],validate="typed")


def typed(raw,rule):
    if rule.prefix:
        raw=regex.sub(r"^\s*"+regex.escape(rule.prefix)+r"\s*[:：]\s*","",raw,count=1,timeout=.05)
    if not raw.strip() or len(raw)>10000:
        raise ValueError()
    if rule.data_type=="date":
        dates=regex.findall(r"(?<!\d)(\d{4})[年./-](\d{1,2})[月./-](\d{1,2})日?(?!\d)",
                            "".join(raw.split()),timeout=.05)
        if len(dates)!=1:
            raise ValueError()
        return date(*map(int,dates[0])).isoformat()
    if rule.data_type=="number":
        value=raw.strip()
        if not regex.fullmatch(r"[-+]?\d{1,15}(?:\.\d{1,12})?",value,timeout=.05):
            raise ValueError()
        try:
            num=Decimal(value)
            if len(num.as_tuple().digits)>15:
                raise ValueError()
            return int(num) if num==num.to_integral() else float(num)
        except InvalidOperation as e:
            raise ValueError() from e
    if rule.data_type=="list":
        value=raw.strip().rstrip("：:。；;")
        if rule.field=="attachments":
            chunks=regex.split(r"\n|[；;]|(?<!\d)(?=\d{1,2}[、.．])",value,timeout=.05)
            chunks=[regex.sub(r"^\s*\d{1,2}[、.．]\s*","",s,timeout=.05) for s in chunks]
        else:
            chunks=regex.split(r"[，,、；;\n]+",value,timeout=.05)
        items=[s.strip() for s in chunks if s.strip()]
        if not items:
            raise ValueError()
        return items
    return raw.strip()

