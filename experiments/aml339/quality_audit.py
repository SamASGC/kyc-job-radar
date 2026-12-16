#!/usr/bin/env python3
"""Read-only evidence-based AML role triage on the original 339-source extractor.

A listing is a lead, not a verified active/recent job or a promise of training.
Never import production state; never post applications or send alerts.
"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
import re
import time
from pathlib import Path
from collections import Counter
from amlradar.sources import Board, relevant
from amlradar.net import Client
from amlradar.model import clean, plain, freshness, date_interval, safe_url

TARGET = {
    "SoF":r"\b(?:source of funds|SoF\b|origen de (?:los )?fondos)\b",
    "SoW":r"\b(?:source of wealth|SoW\b|origen del patrimonio)\b",
    "PEP":r"\b(?:PEPs?|politically exposed persons?)\b",
    "Sanctions screening":r"\b(?:sanctions?|sanctioned (?:entities|individuals))\b",
    "Adverse media":r"\b(?:adverse[ \-‐‑–—]+media|negative[ \-‐‑–—]+(?:media|news))\b",
    "TM":r"\b(?:transaction(?:al)? monitoring|monitoring (?:of )?transactions|transaction alerts?|suspicious transactions?)\b",
    "SAR/STR":r"\b(?:SARs?|STRs?|suspicious (?:activity|transaction) reports?)\b",
    "CDD/EDD/KYB":r"\b(?:CDD|EDD|KYB|KYC|due diligence|customer onboarding)\b",
    "Financial crime investigations":r"\b(?:financial crime investigations?|investigat\w*.{0,80}(?:money laundering|financial crime|fraud)|investigat(?:e|ing|ion|ions) (?:suspicious (?:transactions?|activity)|financial crime|transaction (?:alerts?|fraud))|money laundering investigations?|research (?:regarding )?(?:prospective(?: and existing)?|existing) customers|determining whether activity presents indications of financial crime)\b",
}
RX={k:re.compile(v,re.I) for k,v in TARGET.items()}
MAIN=set(TARGET)-{"CDD/EDD/KYB"}
# Existing KYC/KYB experience is also an independent hiring objective.
# Do not promote generic due diligence, sales onboarding or title-only matches.
RETURN_TAG="CDD/EDD/KYB"
RETURN_DIRECT=re.compile(r"\b(?:KYC|KYB|CDD|EDD|know your (?:customer|client|business)|(?:customer|client|enhanced|ongoing|simplified) due diligence|(?:ultimate )?beneficial owners?(?:hip)?|UBOs?|titular(?:es)? real(?:es)?)\b",re.I)
RETURN_CONTEXTUAL=re.compile(r"\b(?:periodic reviews?|(?:corporate|business|merchant|client|customer) onboarding|(?:corporate|business|client|customer|identity) (?:documents?|documentation)|ownership structures?|risk (?:ratings?|classification)|revisi[oó]n(?:es)? peri[oó]dica(?:s)?|documentaci[oó]n societaria|alta de clientes)\b",re.I)
RETURN_ACTION=re.compile(r"\b(?:review\w*|perform\w*|conduct\w*|verif\w*|assess\w*|investigat\w*|process\w*|validat\w*|identif\w*|analys\w*|analyz\w*|complet\w*|maintain\w*|onboard\w*|collect\w*|carry out|carrying out|check\w*|refresh\w*|remediat\w*|evaluat\w*|resolv\w*|manag\w*|monitor\w*|revis\w*|realiz\w*|valid\w*|analiz\w*|evalu\w*|actualiz\w*)\b",re.I)
RETURN_NON_OPERATIONS=re.compile(r"\b(?:requirements workshops?|user stories|acceptance criteria|delivery[- ]ready backlog|sprint planning|product roadmap|(?:IT|technology) (?:projects?|initiatives)|(?:software|platform|system) (?:implementations?|development|design|releases?)|(?:KYC|KYB|CDD|EDD) (?:technology|platforms?|systems?) (?:portfolio|roadmap|development|implementation)|(?:technical|business) stakeholders)\b",re.I)
RETURN_TITLE=re.compile(r"\b(?:KYC|KYB|CDD|EDD|know your (?:customer|client|business)|(?:customer|client|enhanced|ongoing) due diligence|(?:corporate|business|merchant|client|customer) onboarding|periodic review|client lifecycle|KYC remediation|titularidad real|diligencia debida)\b",re.I)
WEIGHT={"SoF":20,"SoW":20,"PEP":13,"Sanctions screening":16,"Adverse media":16,
        "TM":9,"SAR/STR":7,"CDD/EDD/KYB":3,"Financial crime investigations":8}
COUNTRY=re.compile(r"\b(?:Spain|España|Madrid|Lithuania|Lietuva|Vilnius|Kaunas|Estonia|Tallinn|Malta|Luxembourg)\b",re.I)
SWISS=re.compile(r"\b(?:Switzerland|Swiss|Zurich|Zürich|Geneva|Genève|Basel|Lugano)\b",re.I)
OUTSIDE=re.compile(r"\b(?:United States|USA|Canada|Toronto|Swindon|Birmingham|UK|United Kingdom|India|Singapore|Australia|Brazil|Mexico|Hong Kong|China|Japan|Philippines|Pakistan|Bangladesh|UAE|Dubai|South Africa|New York|London|Berlin|Paris|Bangalore|Bengaluru|Mumbai|Chennai|Malaysia|Kuala Lumpur|Hungary|Budapest|Thailand|Bangkok|New Zealand|Auckland|Turkey|Istanbul|Indonesia|Jakarta|Delhi|Hyderabad|Manila|Sydney|South Korea|Mauritius)\b",re.I)
UNSUPPORTED_LANGUAGE=re.compile(r"\b(?:Maltese|Lithuanian|Estonian|Latvian|German|Deutsch|Dutch|Italian|Polish|Portuguese|Russian|Swedish|Finnish|Danish)\b",re.I)
MANDATORY_WORDS=re.compile(r"\b(?:must|required|mandatory|essential|need to|minimum|at least|fluen\w*|native|proficien\w*|excellent|C1\b|C2\b)\b",re.I)
SENIOR_TITLE=re.compile(r"\b(?:head of|director|chief|deputy mlro|mlro|vice president|vp\b|senior manager|assistant manager|manager|team lead|principal|staff (?:officer|analyst)|global head)\b",re.I)
TECH_TITLE=re.compile(r"\b(?:IT compliance|IT risk|engineer|engineering|developer|architect|product owner|product\s*(?:&|and)\s*delivery(?: specialist)?|product delivery (?:specialist|lead|analyst)|(?:IT|technology|technical) delivery (?:specialist|lead|analyst)|(?:IT|technology|technical) business analyst|KYC (?:platform|systems) (?:specialist|analyst)|account executive|sales|devops|data scientist|designer|cybersecurity)\b",re.I)
PRACTICAL=re.compile(r"\b(?:hands[- ]on|proven|previous|prior|demonstrated|practical|track record|experience (?:in|within|with|handling|conducting|performing|investigating))\b",re.I)
PRIORITY_SKILLS=re.compile(r"\b(?:screening|sanctions?|PEP|adverse[ \-‐‑–—]+media|negative[ \-‐‑–—]+(?:media|news)|source of (?:funds|wealth)|SoF|SoW|transaction monitoring|SAR|STR)\b",re.I)
YEAR_REQUIREMENT=re.compile(r"\b(?:minimum(?: of)?|at least|over|more than|requires?|must have)?\s*(\d+)\s*\+?\s*(?:years?|yrs?)\b",re.I)
DUTY=re.compile(r"\b(?:responsibilit\w*|key responsibilities|your role|what you(?:'ll| will)(?: be doing| do)|key duties|day.to.day|main tasks|functions)\b",re.I)
REQ=re.compile(r"\b(?:requirements?|qualifications?|what (?:you'll|you will) bring|what we look for|must have|your profile|experience & skills|about you|essential skills|criteria|competenc(?:y|ies)\s*(?:&|and)\s*experience|your qualifications)\b",re.I)
OPTIONAL=re.compile(r"\b(?:nice to have|preferred|desirable|would be a plus|advantageous|not required|or equivalent experience)\b",re.I)

def standalone_advantage(line):
    """Recognize only a standalone optional experience statement.
    
    Wallester /careers/96: "... financial crime operations is an advantage".
    Do not waive a separate or compound mandatory clause, or other barriers.
    """
    if re.search(r"\b(?:must|required|mandatory|essential|minimum|at least|need to|non[- ]negotiable|shall|necessary|compulsory|but|however|although|while|whereas|provided|except|unless)\b",line,re.I):
        return False
    return bool(re.fullmatch(
        r"(?:[-•]\s*)?(?:(?:prior|previous|hands[- ]on|proven|practical|demonstrated)\s+)?experience\s+(?:in|with)\s+[^;:.!?()\n]+?\s+(?:is an advantage|will be considered an asset)[.!]?",
        line.strip(),re.I))

# Explicit alternative lists only: never infer that a conjunction or a
# separate mandatory screening clause can be satisfied by generic AML work.
TRANSFERABLE_EXPERIENCE=frozenset(("kyc","kyb","cdd","edd","aml","aml/kyc","kyc/aml","kyc/kyb","aml operations","financial crime operations","anti-money laundering"))
EXPERIENCE_OPTIONS=TRANSFERABLE_EXPERIENCE|frozenset(("transaction monitoring","screening","sanctions screening","sanctions compliance","pep","pep screening","adverse media","source of funds","source of wealth","aml investigations","fraud investigations","financial crime investigations","risk monitoring","fraud operations","credit risk","disputes","payments operations","payments","case management","comparable environment","similar compliance-related role"))
YEAR_WORDS={word:str(i) for i,word in enumerate(("zero","one","two","three","four","five","six","seven","eight","nine","ten","eleven","twelve"))}
YEAR_WORD_PATTERN="(?:"+"|".join(YEAR_WORDS)+")"

def numeric_experience_years(line):
    """Normalize number words only in a years expression, including ranges."""
    # APS Bank's official HTML joins number words to "years" (fiveyears,
    # twoyears). Normalize only complete year-unit expressions.
    line=re.sub(r"\b"+YEAR_WORD_PATTERN+r"(?=(?:years?|yrs?)\b)",
                lambda m:YEAR_WORDS[m.group(0).casefold()]+" ",line,flags=re.I)
    pattern=r"\b"+YEAR_WORD_PATTERN+r"\b(?=\s*(?:\+?\s*(?:years?|yrs?)\b|(?:[-–—]|to)\s*(?:\d+|"+YEAR_WORD_PATTERN+r")\s*\+?\s*(?:years?|yrs?)\b))"
    return re.sub(pattern,lambda m:YEAR_WORDS[m.group(0).casefold()],line,flags=re.I)

def explicit_transferable_alternative(line):
    """Require a complete, bounded experience list with an explicit OR.
    
    No waiver for vendor expertise, mixed mandatory clauses, or examples
    that do not establish an independent alternative.
    """
    s=numeric_experience_years(line.strip().casefold())
    match=re.fullmatch(
        r"(?:[-•]\s*)?(?:(?:minimum(?: of)?|at least|over|more than)\s+)?(?:\d+\s*(?:(?:[-–—]|to)\s*\d+|\+)?\s*(?:years?|yrs?)\s+(?:of\s+)?)?(?:(?:relevant|prior|previous|hands[- ]on|proven|practical|demonstrated)\s+)*experience\s+(?:in|with)\s+(.+?)(?:\s+(?:is\s+)?(?:required|mandatory))?[.!]?",
        s)
    if not match:return False
    options=match.group(1).replace("a comparable analytical or operational environment","comparable environment")
    # VCFC's observed complete alternative list includes "payments" and
    # "a similar compliance‑related role". Neither generic option alone
    # establishes transferable experience; an explicit AML/KYC option is
    # still required by the existing intersection below.
    options=re.sub(r"\ba similar compliance[-‐‑–—]related role\b","similar compliance-related role",options)
    if not re.search(r"\bor\b",options):return False
    items=[x.strip() for x in re.split(r",\s*(?:or\s+)?|\s+or\s+",options)]
    return len(items)>=2 and all(x in EXPERIENCE_OPTIONS for x in items) and bool(set(items)&TRANSFERABLE_EXPERIENCE)

# Exact standalone credential alternatives. Do not waive unrelated
# requirements on the same line, or a quantified experience minimum.
DEGREE_SUBJECT=r"(?:a\s+)?(?:(?:bachelor(?:['’]s)?|master(?:['’]s)?|university|law)\s+)?degree(?:\s+in\s+(?:law|business(?: administration)?|finance|economics|accounting|banking)(?:(?:,\s*(?:or\s+)?|\s+or\s+|\s+and\s+)(?:law|business(?: administration)?|finance|economics|accounting|banking))*)?"
CAMS_SUBJECT=r"(?:a\s+)?CAMS(?:\s+certification)?"

def optional_credential_clause(clause):
    """Recognize the observed Alter Domus wording and bounded equivalents."""
    s=clause.strip().rstrip(".").strip()
    if re.fullmatch(DEGREE_SUBJECT+r"\s+or\s+equivalent\s+(?:(?:professional|work|relevant)\s+)?experience(?:\s+(?:is\s+)?required)?",s,re.I):
        return True
    optional=r"(?:preferable but not essential|preferred but not essential|not essential|not required|preferred|desirable|is an advantage|is a plus)"
    return bool(re.fullmatch(r"(?:"+DEGREE_SUBJECT+"|"+CAMS_SUBJECT+r")\s+(?:\("+optional+r"\)|"+optional+r")",s,re.I))

def mandatory_cams_clause(clause):
    """Only explicit standalone mandatory CAMS, never a preferred credential."""
    return bool(re.fullmatch(r"(?:"+CAMS_SUBJECT+r"\s+(?:is\s+)?(?:required|mandatory|essential)|must (?:hold|have|possess)\s+"+CAMS_SUBJECT+r")[.!]?",clause.strip(),re.I))

def short_sentence(line:str)->str:
    return clean(line)[:230]

def spanish_requirement_evidence(line):
    """Bounded Spanish mandatory wording; called only inside requirements.

    May 8662512/8640678: explicit screening experience independent of
    general AML tenure. Do not infer direct experience from knowledge or
    waive a compound mandatory clause merely because it contains 'ideal'.
    """
    s=line.strip().lstrip("•*- ").strip()
    out=[]
    # Standalone requirement clauses; an explicit preference is not a gate.
    if re.fullmatch(r"(?:se valorar[aá](?: positivamente)?|deseable|valorable|preferiblemente)\s+[^;!?]+[.]?",s,re.I):
        return out
    # The observed May requirements identify a completed degree as a
    # possible barrier, using the same flag as English degree evidence.
    if re.fullmatch(r"titulaci[oó]n universitaria[.]?",s,re.I) or re.fullmatch(
        r"formaci[oó]n universitaria en (?:ADE|Econom[ií]a|Derecho|Finanzas)(?:[, ]+(?:ADE|Econom[ií]a|Derecho|Finanzas|o titulaciones similares))*[.]?",s,re.I):
        out.append("degree")
    m=re.match(r"^(?:(m[ií]nimo(?: de)?|al menos|m[aá]s de)\s+)?(\d+)\s*(?:[-–—]\s*(\d+))?\s*años de experiencia\b",s,re.I)
    if m and not re.search(r"\b(?:deseable|valorable|preferiblemente|se valorar[aá])\b",s,re.I):
        n=int(m[2])
        if n>3 or (n==3 and m[1] and re.fullmatch(r"m[aá]s de",m[1],re.I)):
            out.append("years")
    # Require explicit prior experience in a narrowly named target skill.
    # A list with an OR is not assumed to require every component.
    m=re.fullmatch(r"experiencia(?: espec[ií]fica| previa| pr[aá]ctica| demostrable)? en ([^;:!?]+?)[.]?",s,re.I)
    if m and not re.search(r"\b(?:o|deseable|valorable|preferiblemente|se valorar[aá]|no imprescindible)\b",m[1],re.I):
        if re.search(r"\b(?:AML Screening|Sanctions Screening|screening de sanciones|an[aá]lisis de alertas de screening|Transaction Monitoring|monitorizaci[oó]n de transacciones|an[aá]lisis de operaciones sospechosas|origen de (?:los )?fondos|origen del patrimonio|PEP|adverse media)\b",m[1],re.I):
            out.append("prior_skill")
    return out

def standalone_qualification_line(line):
    """Recognize bounded qualification wording, not a heading or a duty.

    Archived Ganado and Paynovate excerpts; mixed duty/qualification
    statements must not be reclassified wholesale.
    """
    s=line.strip().lstrip("•*- ").strip()
    # Swissquote 744000166960245: explicit minimum experience in the
    # audited role text, despite missing qualification section boundaries.
    # This complete standalone clause is a requirement, not a duty.
    if re.fullmatch(r"minimum\s+(?:of\s+)?\d+\+?\s+years?\s+of\s+experience\s+in\s+client onboarding,\s*KYC/AML,\s*or compliance within the financial sector[.]?",s,re.I):
        return "requirements"
    # Checkout.com archived qualification bullets inside a duty section.
    # Require explicit labels and qualification wording; do not treat a
    # genuine experience-related operational responsibility as a requirement.
    if re.fullmatch(r"experience:\s*(?:minimum|at least)\s+\d+\+?\s+years?\s+of\s+hands[- ]on experience[^;!?\n]+[.]?",s,re.I):
        if not re.search(r"\b(?:preferred|desirable|optional|advantage|but|however|unless)\b",s,re.I):
            return "requirements"
    if re.fullmatch(r"technical savvy:\s*proficiency in using [^;!?\n]+[.]?",s,re.I):
        return "requirements"
    if re.search(r"\b(?:must|required|mandatory|essential|minimum|at least|but|however|unless|whereas|provided)\b",s,re.I):
        return None
    if re.fullmatch(r"knowledge of [^;:!?\n]+? will be considered an asset[.]?",s,re.I):
        return "optional"
    if re.fullmatch(r"demonstrates a strong understanding of [^;:!?\n]+?[.]?",s,re.I):
        if not re.search(r"\b(?:conducts?|performs?|reviews?|investigates?|assesses?|screens?|analyses|analyzes?|escalates?|verifies|monitors?|handles?|files?|drafts?)\b",s,re.I):
            return "requirements"
    return None

def sections(description):
    lines=[clean(x) for x in plain(description).splitlines() if clean(x)]
    mode="unknown"; parsed=[]
    # Section headings (including Essential / Desirable) must reset the previous
    # category. Otherwise optional AML knowledge can be falsely counted as a
    # hands-on responsibility in unrelated payment operations roles.
    h_req=re.compile(r"^(?:what you will need|who we are looking for|what we need from you|essential(?: skills| requirements| qualifications| experience\s*(?:&|and)\s*skills)?|mandatory|minimum qualifications?|skills(?: and| &)? experience|requirements?|qualifications?|criteria|your profile|what you(?:'ll| will) bring|competencies(?: and| &)? experience)\s*:?$",re.I)
    h_optional=re.compile(r"^(?:what would be nice to have|desirable(?: experience)?|nice to have|preferred(?: skills| qualifications| experience)?|additional qualifications?|bonus points|considerable advantages)\s*:?$",re.I)
    # Exact additional labels observed on public FYST, LeoVegas and Spanish
    # employer adverts. Recognize headings, not ordinary duty sentences.
    extra_duty=re.compile(r"^(?:overall purpose of the position|your mission|role expectations and responsibilities|what you will be responsible for|you will be responsible for|responsabilidades(?: principales)?|funciones(?: principales)?|tus funciones|tus tareas|tu misi[oó]n)\s*:?$",re.I)
    extra_req=re.compile(r"^(?:we are committed to responsible gambling, and we are looking for people who can support our ethos\. to apply to this post, you should demonstrate the following characteristics|sobre el perfil|what makes you a great fit|what we.re looking for|our successful candidate will have the following|education\s*,\s*skills\s*(?:&|and)\s*experience|what you need to succeed|(?:qu[eé] )?buscamos(?: en ti)?|requisitos(?: imprescindibles)?|(?:tu )?perfil(?: requerido)?|tus requisitos|formaci[oó]n y experiencia|skills\s*/\s*expectations|skills and capabilities required|the applicant should|the candidate should|eres quien estamos buscando si|we are looking for someone who is passionate about fighting financial crime, and can demonstrate the following key attributes)\s*[:?]?$",re.I)
    extra_optional=re.compile(r"^(?:mejor si tienes|se valorar[aá]|requisitos deseables|valoramos|deseable|puntos extra si)\s*:?$",re.I)
    extra_other=re.compile(r"^(?:ofrecemos|why you.ll love it here|our values|our culture|lo que ofrecemos|qu[eé] ofrecemos|beneficios|we will offer the successful applicant|¿?c[oó]mo lo har[aá]s|¿?con qui[eé]n trabajar[aá]s|additional information)\s*:?$",re.I)
    h_other=re.compile(r"^(?:what (?:you can expect|we offer)|we offer|our benefits|benefits|perks|about us|why join)\s*:?$",re.I)
    for line in lines:
        heading=line.strip()
        # Verifo's actual optional credential bullet contains "qualification",
        # which the generic heading detector would otherwise interpret as a
        # transition back to mandatory requirements.
        if mode=="optional" and re.fullmatch(r"(?:[-•]\s*)?ACAMS or similar qualification would be a strong benefit[.]?",heading,re.I):
            parsed.append((mode,line))
            continue
        # APS Bank groups both Mandatory and Desirable into Skill,
        # Experience and Qualification subsections. A repeated subheading
        # must not silently turn a desirable language/credential into a requirement.
        if mode in ("requirements","optional") and re.fullmatch(r"(?:skill|experience|qualification)\s*:?",heading,re.I):
            parsed.append((mode,line))
            continue
        # Observed Ganado role assignment, not a generic description of a team.
        # Mark this individual sentence only; the next section remains independent.
        if re.match(r"^working within the compliance team,\s*the AML Screening Support Officer will be tasked with screening against\s+",heading,re.I):
            parsed.append(("duties",line))
            continue
        # Observed Checkout.com process automation role: shadowing analysts
        # to understand their workflow does not establish doing their tasks.
        if mode=="duties" and re.fullmatch(r"embed with disputes, CDD, periodic review, and transaction monitoring to learn how analysts actually work\s*[-–—]\s*not how the process doc says they do[.]?",heading,re.I):
            parsed.append(("other",line))
            continue
        # A standalone qualification is not evidence of practical duties,
        # and must not consume the section state of the following line.
        if mode=="duties":
            qualified=standalone_qualification_line(heading)
            if qualified:
                parsed.append((qualified,line))
                continue
        if len(heading)<110 and (h_optional.fullmatch(heading) or extra_optional.fullmatch(heading)):mode="optional"
        elif h_req.fullmatch(heading) or extra_req.fullmatch(heading) or (len(heading)<110 and REQ.search(heading)):mode="requirements"
        elif len(heading)<110 and (extra_duty.fullmatch(heading) or DUTY.search(heading)):mode="duties"
        elif len(heading)<110 and (h_other.fullmatch(heading) or extra_other.fullmatch(heading)):mode="other"
        parsed.append((mode,line))
    return parsed

def strip_contract_cdd(text):
    """Exclude explicit French fixed-term contract labels, not AML CDD.

    Observed Banque de Luxembourg 1265: title suffix "-CDD 24 mois"
    and standalone CDD immediately after "Type de contrat".
    Preserve line boundaries, genuine AML acronyms and original job identity.
    """
    lines=[]
    previous=""
    for line in text.splitlines():
        stripped=line.strip()
        if re.fullmatch(r"CDD[.]?",stripped,re.I) and re.fullmatch(r"type de contrat\s*:?",previous,re.I):
            line=""
        else:
            line=re.sub(r"(?im)(^\s*type de contrat\s*:\s*)CDD(?=\s*(?:$|[.;]))",r"\1",line)
            line=re.sub(r"(?i)(^|[-–—]\s*|\(\s*)CDD\s+(?:de\s+)?\d{1,2}\s+mois(?=\s*(?:$|[).;]))",r"\1",line)
            line=re.sub(r"(?i)(contrat\s+[àa]\s+durée\s+déterminée)\s*\(\s*CDD\s*\)",r"\1",line)
        lines.append(line)
        if stripped:previous=stripped
    return "\n".join(lines)

def localized_review_evidence(evidence):
    """Exact localized lexical cues for human review, never admission.

    These observed excerpts do not establish the entire role, mandatory
    requirements, or actual applicant eligibility. A team remit is not an
    individual responsibility. Sanctions risk assessment is not necessarily
    name screening.
    """
    out=[]
    for mode,line in evidence:
        if re.search(r"\batlikti sustiprinto klientų tapatybės nustatymo\s*\(EDD\)\s*analizes\b",line,re.I):
            kind="possible_edd_duty_lt"
            cues=["EDD"]
            if re.search(r"\btarptautinių sankcijų rizikas\b",line,re.I):
                cues.append("sanctions risk assessment")
        elif re.search(r"\bvous avez une très bonne connaissance des r[èée]glementations AML/KYC\b",line,re.I):
            kind="qualification_only_fr"
            cues=["AML/KYC knowledge"]
        elif re.search(r"\béquipe\s*[«\"]?\s*Sanctions Financières Internationales\s*\(SFI\)",line,re.I):
            kind="team_scope_fr"
            cues=["international financial sanctions"]
        else:
            continue
        out.append({"kind":kind,"section":mode,"cues":cues,"text":short_sentence(line)})
        if len(out)>=6:break
    return out

def missing_duty_diagnostics(evidence, missing):
    """Bounded lexical evidence for offline review, never a duty or admission.
    
    Include the parsed section and preceding short line to investigate heading
    mismatches. A mention, even with an action verb, does not prove a duty.
    """
    out=[]
    previous=""
    for mode,line in evidence:
        if mode!="duties":
            tags=sorted(k for k in missing if RX[k].search(line) or
                        (k==RETURN_TAG and RETURN_DIRECT.search(line)))
            if tags:
                out.append({"section":mode,"skills":tags,"action_word":bool(RETURN_ACTION.search(line)),
                            "text":short_sentence(line),
                            "previous_short_line":short_sentence(previous) if len(previous)<=80 else ""})
                if len(out)>=6:break
        previous=line
    return out

# An explicit country-only list is a set of advertised alternatives, not an
# inferred remote-work permission. Reject city/country ambiguity, Barcelona,
# travel restrictions and unrecognized terms rather than guessing.
TARGET_COUNTRY_OPTIONS=frozenset(("spain","españa","malta","lithuania","lietuva","estonia","luxembourg"))
OTHER_COUNTRY_OPTIONS=frozenset(("south africa","poland","bulgaria","portugal","romania","latvia","cyprus","greece","france","germany","italy","netherlands","belgium","sweden","finland","denmark","norway","ireland","united kingdom","uk","united states","usa","canada","australia","switzerland","czech republic","czechia","hungary","serbia","slovakia","slovenia","austria","croatia"))
def explicit_target_country_options(loc):
    parts=[x.strip().casefold() for x in re.split(r"[/,;]",clean(loc))]
    return (len(parts)>=2 and len(parts)==len(set(parts))
            and set(parts)<=TARGET_COUNTRY_OPTIONS|OTHER_COUNTRY_OPTIONS
            and bool(set(parts)&TARGET_COUNTRY_OPTIONS))

def role_geography(loc):
    loc=clean(loc)
    if not loc:return "unknown"
    # Explicit standalone location from the ZEN CRO listing. Do not
    # infer exclusion from mixed sites, generic remote or a country mention.
    if re.fullmatch(r"(?:(?:Kyiv|Kiev)\s*,\s*)?Ukraine",loc,re.I):return "outside_scope"
    loc=re.sub(r"\bMalta\s+(?:Avenue|Ave|Street|Road|Drive)\b","",loc,flags=re.I)
    # An explicit Barcelona-only role is excluded; mixed sites require review.
    if re.search(r"\bBarcelona\b",loc,re.I):
        if re.search(r"\bMadrid\b|\bVilnius\b|\bTallinn\b|\bLuxembourg\b|\bMalta\b|\bKaunas\b",loc,re.I):
            return "mixed_location_review"
        return "excluded_barcelona"
    if explicit_target_country_options(loc):return "target"
    if COUNTRY.search(loc) and OUTSIDE.search(loc):return "mixed_location_review"
    if COUNTRY.search(loc):return "target"
    if SWISS.search(loc):return "swiss_future"
    if OUTSIDE.search(loc):return "outside_scope"
    if re.search(r"\b(?:Limassol|Nicosia|Cyprus|United Kingdom|Bulgaria|Greece|Latvia|Riga|Romania|France|Germany|Poland|Italy|Portugal|Netherlands|Belgium|Sweden|Finland|Denmark|Norway|Ireland|Dublin)\b",loc,re.I):
        return "outside_scope"
    if re.search(r"\b(?:Sliema|Tas-Sliema|Gzira|Birkirkara|Valletta|St\.? Julian(?:s|'s)?|St\.? Julians)\b",loc,re.I):
        return "target"
    if re.search(r"\b(?:remote|hybrid|EMEA|Europe|worldwide)\b",loc,re.I):return "remote_location_review"
    return "unknown"

def explicit_zen_poland_remote(job):
    """Exact employer-published country restriction when Traffit location is empty.
    Never infer a target country or remote eligibility from a job title.
    A contradictory concrete location remains subject to ordinary review.
    """
    from urllib.parse import urlsplit
    loc=clean(job.get("location"))
    if loc.casefold() not in ("","remote","remote work"):return False
    try:u=urlsplit(str(job.get("url") or ""))
    except ValueError:return False
    return (u.scheme=="https" and u.netloc=="zen.traffit.com"
            and bool(re.fullmatch(r"/public/an/[a-f0-9]{20,128}/?",u.path))
            and loc.casefold() in ("","remote","remote work")
            and bool(re.search(r"\(Poland\s*/\s*Remote\)\s*$",clean(job.get("title")),re.I)))

def evaluate(job, application_verified:bool):
    title=strip_contract_cdd(clean(job.get("title")))
    body=strip_contract_cdd(plain(job.get("description")))
    loc=clean(job.get("location"))
    evidence=sections(body)
    skills={k for k,r in RX.items() if r.search(body)}
    title_skills={k for k,r in RX.items() if r.search(title)}
    skills|=title_skills
    duties={k for mode,line in evidence if mode=="duties" for k,r in RX.items() if r.search(line)}
    # Require operational duties, not just a generic mention in requirements.
    return_context=bool(RETURN_DIRECT.search(title+" "+body))
    return_lines=[line for mode,line in evidence if mode=="duties" and RETURN_ACTION.search(line)
                  and not RETURN_NON_OPERATIONS.search(line)
                  and (RETURN_DIRECT.search(line) or (return_context and RETURN_CONTEXTUAL.search(line)))]
    if return_lines:
        skills.add(RETURN_TAG)
        duties.add(RETURN_TAG)
    else:
        duties.discard(RETURN_TAG)
    flags=[]; barriers=[]; traces=[]
    geo=role_geography(loc)
    if explicit_zen_poland_remote(job):geo="outside_scope"
    if geo=="excluded_barcelona":barriers.append("Solo Barcelona")
    if geo=="outside_scope":barriers.append("Ubicación publicada fuera de países objetivo")
    if explicit_target_country_options(loc):flags.append("Varios países anunciados; confirmar sede concreta y condiciones de contratación")
    if geo in ("unknown","remote_location_review","mixed_location_review"):
        flags.append("Ubicación/posibilidad de trabajar desde país objetivo por verificar")
    if geo=="swiss_future":flags.append("Suiza: vía profesional futura; no asumir elegibilidad actual")
    if SENIOR_TITLE.search(title):barriers.append("Puesto directivo o de alta responsabilidad")
    if TECH_TITLE.search(title):barriers.append("Función técnica/comercial ajena al objetivo")
    if re.search(r"\b(?:Thai|Maltese|Lithuanian|Estonian|Latvian|German|Dutch|Italian|Polish|Portuguese|Russian|Swedish|Finnish|Danish)\s+speaking\b",title,re.I):
        barriers.append("El título exige un idioma adicional no acreditado")
    if re.search(r"\bnight shifts?\b",title,re.I):barriers.append("Turnos nocturnos explícitos en el puesto")
    if not body or len(body)<120:flags.append("Descripción insuficiente; responsabilidades y requisitos no comprobados")
    # Read mandatory requirements as distinct from job duties and desirable qualifications.
    for mode,line in evidence:
        if mode!="requirements" or len(line)>500:continue
        # APS.98.26: exact unqualified alternatives under Mandatory /
        # Qualification. The different APS.106.26 "Ideally ..." formulation
        # is deliberately not matched. No equivalence to MQF5 is assumed.
        credential_line=re.sub(r"[\u200b\u200c\u200d\ufeff]","",line).strip().lstrip("•*- ").strip()
        if re.fullmatch(r"b\s*achelor(?:['’]s)?\s+degree\s+or\s+MCAST\s+diploma\s+or\s+recognised\s+AML/CFT\s+certification\s+at\s+MQF\s*5\s+level\s+or\s+higher[.;]?",credential_line,re.I):
            barriers.append("Titulación, diploma MCAST o certificación AML/CFT MQF5 obligatoria no acreditada")
            traces.append({"kind":"mqf5_credential_requirement","text":short_sentence(line)})
        # Alter Domus 22991: an affirmative completed-degree requirement
        # under "Your profile", not merely a preference or a degree mention.
        # Avarda Group 8888755 / 8888725: the semicolon separates a
        # required completed degree from optional professional certificates.
        # Match the complete observed formulation, not any "degree" mention
        # and not a degree/experience alternative.
        if (re.fullmatch(r"you hold a university degree[.;]?",credential_line,re.I)
                or re.fullmatch(r"bachelor['’]s degree\s*;\s*CAMS,\s*ICA\s+or\s+equivalent\s+is\s+a\s+plus[.]?",credential_line,re.I)):
            barriers.append("Titulación universitaria terminada obligatoria no acreditada")
            traces.append({"kind":"explicit_degree_requirement","text":short_sentence(line)})
        # Independently delimited optional credential clauses cannot waive
        # remaining language, tenure or practical-experience requirements.
        clauses=line.split(";")
        line=";".join(x for x in clauses if not optional_credential_clause(x))
        if not line.strip():continue
        for clause in line.split(";"):
            if mandatory_cams_clause(clause):
                barriers.append("Certificación CAMS obligatoria no acreditada")
                traces.append({"kind":"cams_requirement","text":short_sentence(clause)})
        if OPTIONAL.search(line):continue
        for kind in spanish_requirement_evidence(line):
            if kind=="degree":
                flags.append("Titulación universitaria terminada posiblemente obligatoria (Derecho en curso)")
                traces.append({"kind":"degree_requirement","text":short_sentence(line)})
            elif kind=="years":
                barriers.append("Exige más de tres años de experiencia")
                traces.append({"kind":"years_requirement","text":short_sentence(line)})
            elif kind=="prior_skill":
                barriers.append("Experiencia práctica previa en funciones objetivo aparentemente requerida")
                traces.append({"kind":"prior_skill_requirement","text":short_sentence(line)})
        # A nationality adjective in a regulatory requirement is not by itself
        # a language requirement. Remove only explicitly non-language phrases;
        # any remaining unsupported language is still assessed conservatively.
        language_line=re.sub(r"\b(?:Maltese|Lithuanian|Estonian|Latvian|German|Dutch|Italian|Polish|Portuguese|Russian|Swedish|Finnish|Danish)\s+(?:AML(?:/CFT)?\s+)?(?:laws?|legislation|regulations?|regulatory (?:framework|requirements?|environment)|market|financial (?:sector|regulations?))\b","",line,flags=re.I)
        # A jurisdiction issuing a criminal-record certificate is not a
        # language qualification. Observed in Danske Bank AML Officer 25149.
        # Remove only the exact issuing-authority phrase when certificate context
        # is explicit; preserve any independent language clause on the same line.
        if re.search(r"\bcriminal record certificates?\b|\bcriminal record certificate\(s\)",line,re.I):
            language_line=re.sub(r"\bissued by Lithuanian or foreign authorities\b","",language_line,flags=re.I)
        # Swissquote: "Proficiency in French and English, written and spoken;
        # German is an advantage". Remove only an independently delimited,
        # exact optional-language clause from language matching; never waive
        # a mandatory mention of that language in another clause.
        def optional_language_clause(clause):
            match=re.fullmatch(r"\s*([A-Za-z]+)\s+is an advantage[.!]?\s*",clause,re.I)
            return bool(match and UNSUPPORTED_LANGUAGE.fullmatch(match.group(1)))
        language_line=";".join(clause for clause in language_line.split(";")
                               if not optional_language_clause(clause))
        # Baker Tilly archive 17014193750: English is required, Maltese
        # explicitly an asset. Remove only the bounded optional clause from
        # language matching; do not remove other requirements or mentions.
        language_line=re.sub(r",\s*with proficiency in Maltese considered an asset(?=\s*(?:[,;.!?]|$))","",language_line,flags=re.I)
        if UNSUPPORTED_LANGUAGE.search(language_line) and MANDATORY_WORDS.search(line):
            language_alternative=bool(re.search(
                r"\b(?:English|Spanish|French)\s*(?:and\s*/\s*or|or|/)\s*(?:Maltese|Lithuanian|Estonian|Latvian|German|Russian|Italian|Polish|Dutch|Portuguese)\b|"
                r"\b(?:Maltese|Lithuanian|Estonian|Latvian|German|Russian|Italian|Polish|Dutch|Portuguese)\s*(?:or|/)\s*(?:English|Spanish|French)\b",
                language_line,re.I))
            if not language_alternative:barriers.append("Idioma adicional obligatorio no acreditado")
            traces.append({"kind":"language_alternative" if language_alternative else "language_requirement","text":short_sentence(line)})
        if re.search(r"\b(?:bachelor(?:'s)?|master(?:'s)?|university|law)\s+(?:degree|diploma)\b|\b(?:university degree|degree in (?:law|finance|business|economics|accounting|banking)|completed degree)\b",line,re.I) and MANDATORY_WORDS.search(line):
            flags.append("Titulación universitaria terminada posiblemente obligatoria (Derecho en curso)")
            traces.append({"kind":"degree_requirement","text":short_sentence(line)})
        # A range (e.g. 2–4 years) is not a four-year minimum.
        # Remove the range upper bound before existing minimum checks.
        minimum_line=re.sub(r"\b(\d+)\s*(?:[-–—]|to)\s*\d+\s*\+?\s*(years?|yrs?)\b",r"\1 \2",numeric_experience_years(line),flags=re.I)
        n=[int(m.group(1)) for m in YEAR_REQUIREMENT.finditer(minimum_line)]
        if n and max(n)>3 and re.search(r"\bexperience\b",line,re.I) and not OPTIONAL.search(line):
            barriers.append("Exige más de tres años de experiencia")
            traces.append({"kind":"years_requirement","text":short_sentence(line)})
        if re.search(r"\bEnglish\b.{0,30}\bC2\b|\bC2\b.{0,30}\bEnglish\b",line,re.I) and MANDATORY_WORDS.search(line):
            if not re.search(r"\bC1\s*(?:[/–-]|or|to)\s*C2\b",line,re.I):
                barriers.append("Inglés C2 obligatorio no acreditado")
                traces.append({"kind":"english_c2_requirement","text":short_sentence(line)})
        if PRACTICAL.search(line) and PRIORITY_SKILLS.search(line) and not standalone_advantage(line):
            alternatives=explicit_transferable_alternative(line)
            if not alternatives:
                barriers.append("Experiencia práctica previa en funciones objetivo aparentemente requerida")
            traces.append({"kind":"prior_skill_alternative" if alternatives else "prior_skill_requirement","text":short_sentence(line)})
        if re.search(r"\bexperience working in a local bank\b",line,re.I) and MANDATORY_WORDS.search(line):
            barriers.append("Experiencia obligatoria en un banco local no acreditada")
            traces.append({"kind":"local_bank_requirement","text":short_sentence(line)})
        if re.search(r"\b(?:banking|bank)\s+experience\b",line,re.I) and MANDATORY_WORDS.search(line):
            flags.append("Experiencia bancaria específica: comprobar si pagos/KYB es válida")
            traces.append({"kind":"banking_requirement","text":short_sentence(line)})
    # No hiring acceptance, training or legal-entity licensing can be inferred from missing requirements.
    if not any(mode=="requirements" for mode,_ in evidence):
        flags.append("Sección de requisitos no delimitada; no afirmar ausencia de experiencia previa")
    if not any(mode=="duties" for mode,_ in evidence):
        flags.append("Responsabilidades no delimitadas; comprobar si las funciones son prácticas")
    if re.search(r"\bFrench\b",body,re.I) and re.search(r"\b(?:C1|C2|native)\b.{0,45}\bFrench\b|\bFrench\b.{0,45}\b(?:C1|C2|native)\b",body,re.I):
        flags.append("Francés C1/C2 o nativo posiblemente exigido; perfil acreditado B2")
    if re.search(r"\b(?:Ashby.publishedAt|last publication)\b",str(job.get("date_field",""))+" "+str(job.get("date_semantics","")),re.I):
        flags.append("Fecha Ashby podría reflejar republicación: no equivale a primera publicación demostrada")
    if not (skills & MAIN) and not return_lines:
        flags.append("No acredita funciones objetivo ni tareas operativas KYC/KYB")
    recency=freshness(job.get("date"),hours=72)
    if recency!="fresh":flags.append("Publicación no confirmada dentro de las últimas 72 horas: "+recency)
    if not application_verified:flags.append("Candidatura directa no verificada")
    # Capture a local phrase, never the first 230 characters of an
    # arbitrarily long employer page that merely contains a training claim.
    role_training=[]
    for mode,line in evidence:
        for m in re.finditer(
            r"(?:receive|provide|given|offer) (?:an? )?(?:extensive |structured |comprehensive |on.the.job )?training|training on how to",
            line,re.I):
            excerpt=line[max(0,m.start()-65):min(len(line),m.end()+200)]
            if re.search(r"financial crime|money laundering|investigat|fraud|sanctions|screening|\bAML\b|\bKYC\b",excerpt,re.I):
                role_training.append(clean(excerpt)[:250])
                break
        if len(role_training)>=3:break
    score=sum(WEIGHT[k] for k in skills)+sum(WEIGHT[k]//3 for k in duties)
    if geo=="target":score+=12
    if "SoF" in skills and "SoW" in skills:score+=5
    if "PEP" in skills and "Sanctions screening" in skills:score+=4
    score-=len(set(barriers))*20
    score-=len(set(flags))*2
    if barriers:classif="not_recommended"
    elif not (skills & MAIN) and not return_lines:classif="low_incremental_learning"
    elif recency=="fresh" and application_verified and geo=="target" and not [f for f in flags if f!="Varios países anunciados; confirmar sede concreta y condiciones de contratación"]:
        classif="possible_match_confirmed_recent"
    else:classif="manual_review"
    return {"class":classif,"score":score,"geography":geo,"functions":sorted(skills),
        "explicit_duties":sorted(duties),"barriers":list(dict.fromkeys(barriers)),
        "uncertainties":list(dict.fromkeys(flags)),
        "requirement_evidence":traces[:7],
        "duty_evidence":([{"skill":k,"text":short_sentence(line)} for mode,line in evidence if mode=="duties" for k,rx in RX.items() if rx.search(line) and k in MAIN]+[{"skill":RETURN_TAG,"text":short_sentence(line)} for line in return_lines])[:8],
        # Diagnostic only, retained in per-source evidence artifacts; never
        # read by triage or used to claim job duties.
        "localized_review_evidence":localized_review_evidence(evidence)
            if application_verified and geo in ("target","swiss_future") and not barriers else [],
        "missing_duty_diagnostics":missing_duty_diagnostics(evidence,skills-duties)
            if application_verified and geo in ("target","swiss_future") and not barriers and skills-duties else [],
        "publication_status":recency,"original_posting_date":job.get("date"),
        "date_field":job.get("date_field"),"application_verified":application_verified,
        "training_mentioned":bool(role_training),"training_evidence":role_training,
        "training_note":"El anuncio puede mencionar formación, pero no demuestra acceso a todas las funciones objetivo." if role_training else
        "No se presume formación técnica ni aceptación de candidatos sin experiencia práctica."}

# Selection only: already-present posting descriptions can rescue neutral
# operational titles. No extra detail requests just to obtain a description.
# Require action + named financial-crime task in a recognized duty section;
# this never substitutes for the full evaluator or application verification.
NEUTRAL_OPERATION_TITLE=re.compile(r"\b(?:operations?|operaciones|underwrit\w*|client services?|investor services?|investor registration|account opening|merchant services?|back[- ]office|payments?|customer protection|player protection|registro de inversores|apertura de cuentas|analista de clientes)\b",re.I)
def description_candidate(job):
    title=clean(job.get("title"))
    if not NEUTRAL_OPERATION_TITLE.search(title) or SENIOR_TITLE.search(title) or TECH_TITLE.search(title):
        return False
    if role_geography(job.get("location")) in ("outside_scope","excluded_barcelona"):return False
    body=plain(job.get("description"))
    if not body:return False
    for mode,line in sections(body):
        if mode!="duties" or not RETURN_ACTION.search(line) or RETURN_NON_OPERATIONS.search(line):continue
        if RETURN_DIRECT.search(line) or any(RX[k].search(line) for k in MAIN-{"Financial crime investigations"}) or RX["Financial crime investigations"].search(line):
            return True
    return False

def candidate(job):
    title=clean(job.get("title"))
    if description_candidate(job):return True
    return relevant(job) or bool(RETURN_TITLE.search(title)) or bool(re.search(
        r"\b(?:merchant (?:risk|review)|account (?:review|verification)|financial (?:investigator|integrity)|payment investigations?|transaction(?:al)? monitoring|sanctions? screening|(?:PEP|adverse media) screening|(?:junior |senior )?AML analyst)\b",title,re.I))

def prioritize(job):
    title=clean(job.get("title"))
    loc=role_geography(job.get("location"))
    date=job.get("date")
    interval=date_interval(date)
    recent=freshness(date,hours=72)
    # Priority is to inspect possible fresh and local vacancies, NOT alphabetical titles.
    relevance=sum(WEIGHT[k] for k,rx in RX.items() if rx.search(title+" "+str(job.get("description",""))))
    geo_rank={"target":0,"swiss_future":1,"remote_location_review":2,
              "mixed_location_review":3,"unknown":4,"excluded_barcelona":6,"outside_scope":7}[loc]
    fresh_rank={"fresh":0,"boundary":1,"undated":2,"old":3,"future":4}[recent]
    date_ts=interval[0].timestamp() if interval else 0
    return (geo_rank, fresh_rank, -relevance, -date_ts, title.casefold())

def collect(sources,limit=8,timeout=10,minutes=2,offset=0):
    records=[];counters=Counter()
    for source in sources:
        c=Client(timeout=timeout,deadline=time.monotonic()+minutes*60)
        board=Board(source,c,max_minutes=minutes)
        result={"source_id":source["id"],"employer":source["name"],
                "state":"error","total_listed":None,"relevant_leads":None,
                "sample_limit":limit,"audited":[],"warnings":[]}
        try:
            all_jobs=board.listing()
            candidates=[j for j in all_jobs if candidate(j)]
            candidates.sort(key=prioritize)
            selected=candidates[offset:offset+limit]
            remainder=candidates[offset+limit:]
            result.update(state="listing_extracted",total_listed=len(all_jobs),
                          relevant_leads=len(candidates),list_complete=board.complete,
                          audited_offset=offset,
                          skipped_before=min(offset,len(candidates)),
                          skipped_after=len(remainder),
                          next_offset=offset+len(selected) if remainder else None,
                          skipped_leads=max(0,len(candidates)-len(selected)),
                          unreviewed_next=[{
                              "title":clean(x.get("title")),"url":x.get("url"),
                              "location":clean(x.get("location")),"date":x.get("date")}
                              for x in remainder[:15]])
            for job in selected:
                verification=False;err=""
                if source["route"][0]=="employer_external_jobs" or job.get("listing_only_external"):
                    err="El enlace externo no prueba que la ficha y candidatura sigan activas"
                else:
                    try:
                        board.hydrate(job)
                        if "_page" not in job:board.read_post(job)
                        board.verify(job)
                        verification=True
                    except Exception as e:
                        err=type(e).__name__+": "+str(e)[:160]
                evaluation=evaluate(job,verification)
                result["audited"].append({
                    "title":clean(job.get("title")),"url":job.get("url"),
                    "apply_url":job.get("apply_url") if verification else None,
                    "location":clean(job.get("location")),
                    "hiring_organization":clean(job.get("hiring_organization")),
                    "description_length":len(plain(job.get("description"))),
                    "verification_error":err,"evaluation":evaluation})
            result["warnings"]=board.warnings[:8]
            counters["listings_extracted"]+=1
        except Exception as e:
            result["error"]=type(e).__name__+": "+str(e)[:230]
            result["state"]="listing_failed";counters["listings_failed"]+=1
        counters["records_read"]+=len(result["audited"])
        print("QUALITY_SOURCE",json.dumps({
            "id":result["source_id"],"state":result["state"],
            "listed":result["total_listed"],"leads":result["relevant_leads"],
            "audited":len(result["audited"]),
            "skipped":result.get("skipped_leads"),
            "classes":dict(Counter(x["evaluation"]["class"] for x in result["audited"])),
            "error":result.get("error")},ensure_ascii=False),flush=True)
        records.append(result)
    return records,dict(counters)

def test():
    core={"title":"AML & KYC Operations Associate","description":"""Responsibilities
    Review PEP, sanctions and adverse media screening alerts.
    Assess source of funds and source of wealth.
    Requirements
    2 years of experience in KYC or KYB.
    English fluency required.""","location":"Vilnius, Lithuania",
    "date":dt.datetime.now(dt.timezone.utc).isoformat(),"date_field":"Greenhouse.first_published"}
    good=evaluate(core,True)
    assert good["class"]=="possible_match_confirmed_recent",good
    assert "SoF" in good["functions"] and "PEP" in good["functions"]
    bad=dict(core,description=core["description"].replace(
        "2 years of experience in KYC or KYB.",
        "Prior hands-on experience with PEP and sanctions screening required."))
    assert evaluate(bad,True)["class"]=="not_recommended"
    uncertain=dict(core,date=None)
    assert evaluate(uncertain,True)["class"]=="manual_review"
    assert evaluate(dict(core,location="Barcelona, Spain"),True)["class"]=="not_recommended"
    assert evaluate(dict(core,location="Malta Avenue, Texas"),True)["class"]=="manual_review" or evaluate(dict(core,location="Malta Avenue, Texas"),True)["class"]=="not_recommended"
    foreign=dict(core,description=core["description"]+"\\nFluent Lithuanian required.")
    assert evaluate(foreign,True)["class"]=="not_recommended"
    assert evaluate(dict(core,description="KYC and CDD only"),True)["class"]=="low_incremental_learning" or evaluate(dict(core,description="KYC and CDD only"),True)["class"]=="manual_review"
    assert role_geography("Madrid / Barcelona")=="mixed_location_review"
    assert evaluate(dict(core,description=core["description"]+"\nExcellent English and Maltese required."),True)["class"]=="not_recommended"
    assert evaluate(dict(core,title="Sanctions & Fraud Manager"),True)["class"]=="not_recommended"
    assert role_geography("Limassol, Cyprus")=="outside_scope"
    assert role_geography("Tas-Sliema")=="target"
    assert role_geography("Budapest, Hungary")=="outside_scope"
    assert role_geography("Toronto - Cross Border")=="outside_scope"
    assert role_geography("Kuala Lumpur, Malaysia")=="outside_scope"
    assert evaluate(dict(core,title="IT Compliance Analyst"),True)["class"]=="not_recommended"
    assert evaluate(dict(core,title="FinCrime Investigator - Fraud (Thai Speaking)"),True)["class"]=="not_recommended"
    alt=dict(core,description=core["description"].replace(
        "English fluency required.","Fluent in English and/or Russian."))
    assert not any("Idioma adicional obligatorio" in x for x in evaluate(alt,True)["barriers"])
    assert not any("Titulación universitaria" in x for x in evaluate(
        dict(core,description=core["description"]+"\nExcellent analytical skills with a high degree of initiative."),True)["uncertainties"])
    junior=dict(core,title="Junior AML",description="\n".join([
        "Our junior specialist will receive extensive training on how to conduct investigations",
        "to identify financial crime, including money laundering and fraud.",
        "Key Responsibilities",
        "Conducting investigations to identify financial crime and writing findings.",
        "Criteria",
        "Fluent English and analytical skills required."]))
    assert "Financial crime investigations" in evaluate(junior,True)["functions"]
    assert evaluate(junior,True)["training_mentioned"]
    official_junior=dict(core,title="Junior AML",description="\n".join([
        "Our company is seeking a junior AML specialist who will receive extensive training",
        "on how to conduct investigations to identify financial crime.",
        "Key Responsibilities",
        "Determining whether activity presents indications of financial crime, including money laundering and fraud;",
        "Research regarding prospective and existing customers to assess client risk.",
        "Criteria",
        "Fluent English is required."]))
    reviewed=evaluate(official_junior,True)
    assert "Financial crime investigations" in reviewed["explicit_duties"],reviewed
    assert reviewed["training_mentioned"] and "training" in reviewed["training_evidence"][0].lower(),reviewed
    regulatory=dict(core,title="Junior Compliance Analyst",description="\n".join([
        "Duties & Responsibilities",
        "Supporting the Data Protection Officer, including investigating potential breaches",
        "and subject access requests; checking regulatory compliance calendars.",
        "Competencies & Experience",
        "Proficiency with MS Office and banking legislation."]))
    assert evaluate(regulatory,True)["class"]=="low_incremental_learning"
    assert "Financial crime investigations" not in evaluate(regulatory,True)["functions"]
    optional_role=dict(core,title="Payment Operations Analyst",description="\n".join([
        "Key Areas of Responsibilities",
        "Assist with incoming payments and merchant settlements.",
        "What we need from you:",
        "Essential",
        "Previous payments operations experience required.",
        "Desirable",
        "Knowledge of EMI operations and AML/compliance processes, including RFIs and transaction monitoring.",
        "What you can expect from us:",
        "Hybrid work."]))
    parsed=sections(optional_role["description"])
    assert any(mode=="optional" and "transaction monitoring" in line for mode,line in parsed),parsed
    assert not any(mode=="duties" and "transaction monitoring" in line for mode,line in parsed),parsed
    assert "TM" not in evaluate(optional_role,True)["explicit_duties"]
    assert evaluate(dict(core,title="Engineering Lead - Fincrime"),True)["class"]=="not_recommended"
    assert evaluate(dict(core,title="Senior KYC Analyst (Night shifts)"),True)["class"]=="not_recommended"
    bridge=dict(core,title="AML & Fraud Risk Analyst",description="\n".join([
        "What you'll be doing:",
        "Conducting PEP, Sanctions, and Adverse Media screening alert investigations and escalations;",
        "Conducting Enhanced Due Diligence checks;",
        "What you'll bring:",
        "Previous compliance experience.",
        "Knowledge of AML regulations is desirable."]))
    bridge_evidence=evaluate(bridge,True)
    assert {"PEP","Sanctions screening","Adverse media"}.issubset(
        set(bridge_evidence["explicit_duties"])),bridge_evidence
    assert any(mode=="requirements" and "Previous compliance" in line for mode,line in
               sections(bridge["description"])),sections(bridge["description"])
    # Merely listing screening as a requirement is NOT proof of doing it.
    qualifications_only=dict(core,title="Compliance Specialist",description="\n".join([
        "What you'll be doing:",
        "Support operational onboarding and payment reconciliations.",
        "What you'll bring:",
        "Knowledge of PEP sanctions screening and adverse media required."]))
    assert not ({"PEP","Sanctions screening","Adverse media"} &
                set(evaluate(qualifications_only,True)["explicit_duties"]))
    # This original Workable listing previously yielded ZERO title matches even
    # though two live Malta jobs were explicitly named Transaction Monitoring Specialist.
    for title in ("Transaction Monitoring Specialist", "Senior Transaction Monitoring Specialist",
                  "Junior AML Analyst", "Sanctions Screening Officer"):
        assert candidate({"title":title,"description":"","location":"Ta' Xbiex, Malta"}),title
    assert not candidate({"title":"Account Executive","description":"","location":"Malta"})
    print("QUALITY_SELFTEST_PASSED",flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--ids",default="vinted,verifo-lithuania,demivolt-lithuania,n26,corpay,wise")
    p.add_argument("--max-details",type=int,default=8)
    p.add_argument("--offset",type=int,default=0)
    p.add_argument("--minutes-per-source",type=int,default=2)
    p.add_argument("--timeout",type=int,default=10)
    p.add_argument("--out",default="quality_results.json")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    test()
    if args.self_test:return
    if not 1<=args.max_details<=12 or not 1<=args.minutes_per_source<=4 or not 0<=args.offset<=5000:raise SystemExit("Limits exceeded")
    by={x["id"]:x for x in json.loads(Path("fuentes.json").read_text(encoding="utf-8"))["sources"]}
    ids=[x.strip() for x in args.ids.split(",") if x.strip()]
    if not ids or len(ids)>8 or len(set(ids))!=len(ids):raise SystemExit("1-8 distinct IDs required")
    if any(x not in by for x in ids):raise SystemExit("Unconfigured source")
    before=Path("fuentes.json").read_bytes()
    records,counts=collect([by[x] for x in ids],limit=args.max_details,
                           timeout=args.timeout,minutes=args.minutes_per_source,offset=args.offset)
    assert before==Path("fuentes.json").read_bytes()
    ranks=Counter(x["evaluation"]["class"] for r in records for x in r["audited"])
    result={"checked_at_utc":dt.datetime.now(dt.timezone.utc).isoformat(),
            "mode":"READ_ONLY_ISOLATED_NO_PRODUCTION_DATA",
            "limits":"Truncated sample of title-filtered leads, not an exhaustive audit of all postings",
            "application_definition":"HTTP 200 form or ATS application evidence, not confirmed actual acceptance",
            "total_configured_sources":len(by),
            "sources_requested":ids,"summary":counts|{"classes":dict(ranks)},
            "sources":records}
    Path(args.out).write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print("QUALITY_SUMMARY",json.dumps(result["summary"],ensure_ascii=False),flush=True)

if __name__=="__main__":main()
