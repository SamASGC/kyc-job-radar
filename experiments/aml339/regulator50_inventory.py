"""Exact current-inventory receipt contract for the two regulator50 sources.

No network, no history mutation, no permanent minimum headcount. The caller
must independently extract the current public inventory before creating proof.
"""
import re
from urllib.parse import urlsplit
from two_lane_alert_preview import listing_identity

SCHEMA="aml339_regulator50_inventory_v1"
METHODS={
    "reg50-nomupay-europe":("personio_html_xml_exact","nomupay.jobs.personio.com",r"/job/[1-9][0-9]*",100),
    "reg50-mifinity-malta":("mifinity_open_roles_exact","mifinity.com",r"/career/[a-z0-9]+(?:-[a-z0-9]+)*",25),
}

def inventory_proof(sid,urls):
    method,host,pattern,limit=METHODS[sid]
    if not isinstance(urls,(list,tuple)) or not 0<len(urls)<=limit:
        raise ValueError("Positive bounded regulator50 inventory required")
    canonical=[]
    for url in urls:
        if not isinstance(url,str):raise ValueError("Invalid regulator50 job URL")
        u=urlsplit(url)
        path=u.path.rstrip("/")
        if u.scheme!="https" or u.netloc!=host or u.query or u.fragment or not re.fullmatch(pattern,path):
            raise ValueError("Unreviewed regulator50 job identity")
        canonical.append("https://"+host+path)
    if len(canonical)!=len(set(canonical)):raise ValueError("Duplicate regulator50 inventory identity")
    keys=sorted(listing_identity(sid,{"url":u}) for u in canonical)
    if not all(keys) or len(keys)!=len(set(keys)):raise ValueError("Untrackable regulator50 job identity")
    return {"schema":SCHEMA,"method":method,"source_id":sid,
            "expected_urls":sorted(canonical),"expected_listing_role_keys":keys,
            "expected_count":len(keys)}

def reconciled(sid,role):
    """Fail closed on absent, contradictory or incomplete current receipts."""
    try:
        if not isinstance(role,dict) or role.get("source_id")!=sid:return False
        proof=role["inventory_reconciliation"]
        if not isinstance(proof,dict) or proof!=inventory_proof(sid,proof["expected_urls"]):return False
        keys=role["listing_role_keys"];rows=role["audited"]
        n=role["total_listed"];matched=role["relevant_leads"]
        return (role.get("state")=="listing_extracted" and role.get("list_complete") is True
                and type(n) is int and n==proof["expected_count"]
                and isinstance(keys,list) and sorted(keys)==proof["expected_listing_role_keys"]
                and type(role.get("listing_untrackable_count")) is int and role["listing_untrackable_count"]==0
                and isinstance(rows,list) and type(matched) is int and 0<=matched<=n and matched==len(rows)
                and all(isinstance(r,dict) and isinstance(r.get("evaluation"),dict) for r in rows)
                and type(role.get("unverified_in_scope")) is int and role["unverified_in_scope"]==0
                and role.get("errors")==[])
    except (KeyError,TypeError,ValueError):return False

def envelope_verified(sid,envelope):
    return (envelope.get("verified") is True and envelope.get("sources_requested")==[sid]
            and isinstance(envelope.get("sources"),list) and len(envelope["sources"])==1
            and reconciled(sid,envelope["sources"][0]))
