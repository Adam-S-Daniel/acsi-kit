#!/usr/bin/env python3
"""Render the page against built datasets with a mocked dashboard runtime.

Usage: python3 dashboard/smoke/mk.py <page.html> <datasets dir> <work dir>
Writes <work dir>/test.html.
A packed dataset ({"gz": ...}, dashboard/refresh/pack_datasets.py) goes through the page's own loader.
A row dataset's nested cells become JSON text, as the Dashboard runtime hands them over.
Live-only datasets (open_prs, merged_prs, open_issues, eval_ingests) are empty here; any other unknown id stays loading.
"""
import glob
import json
import os
import sys

page, ds_dir, work = sys.argv[1:4]
ds = {os.path.basename(f)[:-5]: json.load(open(f)) for f in glob.glob(os.path.join(ds_dir, "*.json"))}


def as_runtime(rows):
    """The Dashboard hands a row dataset's nested list or object cell to the page as JSON text."""
    if not isinstance(rows, list):
        return rows
    return [{k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in r.items()} if isinstance(r, dict) else r for r in rows]


ds = {k: as_runtime(v) for k, v in ds.items()}
for k in ["open_prs", "merged_prs", "open_issues", "eval_ingests"]:
    ds.setdefault(k, [])
mock = """<script>
const DS=%s; const calcs={}; let params={}; let cb=null; const asRuntime=v=>Array.isArray(v)?v.map(r=>r&&typeof r==='object'?Object.fromEntries(Object.entries(r).map(([k,c])=>[k,c&&typeof c==='object'?JSON.stringify(c):c])):r):v;
window.dash={colors:['#36c','#c63'],loader(id,o){const d=DS[id]; if(!d||!d.gz) return; delete DS[id]; o.fn({answer:d}).then(v=>{DS[id]=asRuntime(v); cb&&cb();});},calc(id,o){calcs[id]=o;},
 data(id){ if(id in DS) return {status:'ok',data:DS[id]}; const c=calcs[id]; if(c){const ins=c.inputs.map(i=>this.data(i)); if(ins.every(x=>x.status==='ok')) return {status:'ok',data:c.fn(...ins.map(x=>x.data))}; return {status:'loading'};} return {status:'loading'};},
 onData(f){cb=f;}, params(){return params;}, setParams(p){Object.assign(params,p); cb&&cb();}, setLink(){}};
</script>""" % json.dumps(ds)
with open(os.path.join(work, "test.html"), "w") as f:
    f.write('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="dash-root">' + mock + open(page).read()
            + "<script>setTimeout(()=>cb&&cb(),0)</script></div></body></html>")
