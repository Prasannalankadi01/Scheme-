"""Regenerates data/rules/demo_schemes.json. All schemes here are FICTIONAL."""
import json
from pathlib import Path


def rule(sid, n, field, operator, value, condition, condition_te):
    return {"id": f"{sid}-r{n}", "scheme_id": sid, "field": field, "operator": operator,
            "value": value, "condition": condition, "condition_te": condition_te,
            "source_document": f"{sid}.pdf", "source_page": 2, "verification": "demo"}


def scheme(sid, level, state, category, name, name_te, summary, summary_te, benefit,
           benefit_te, keywords, rules, documents):
    steps = [
        ["Check eligibility", "అర్హతను తనిఖీ చేయండి",
         "Confirm every condition in the official guideline.",
         "అధికారిక మార్గదర్శకంలో ప్రతి షరతును నిర్ధారించుకోండి."],
        ["Collect documents", "పత్రాలు సేకరించండి",
         "Keep clear copies of each item in the checklist.",
         "జాబితాలోని ప్రతి పత్రం యొక్క స్పష్టమైన ప్రతులు ఉంచుకోండి."],
        ["Submit application", "దరఖాస్తు సమర్పించండి",
         "DEMO step: use the official portal or service centre of the real scheme.",
         "డెమో దశ: నిజమైన పథకం యొక్క అధికారిక పోర్టల్ లేదా సేవా కేంద్రాన్ని ఉపయోగించండి."],
        ["Keep the receipt", "రసీదు భద్రపరచండి",
         "Note the acknowledgement number for follow-up.",
         "తదుపరి విచారణ కోసం రసీదు సంఖ్యను రాసుకోండి."],
    ]
    return {
        "id": sid, "demo": True, "level": level, "state": state, "category": category,
        "name": name, "name_te": name_te, "summary": summary, "summary_te": summary_te,
        "benefit": benefit, "benefit_te": benefit_te, "official_url": None,
        "source_document": f"{sid}.pdf", "rules": rules,
        "documents": [{"id": d, "name": en, "name_te": te} for d, en, te in documents],
        "steps": [{"title": a, "title_te": b, "detail": c, "detail_te": d}
                  for a, b, c, d in steps],
        "pages": [
            {"page": 1, "text": f"DEMO sample. {name}. {summary} Benefit: {benefit} "
                                f"Keywords: {keywords}. {name_te}. {summary_te}"},
            {"page": 2, "text": f"DEMO sample. Eligibility for {name}: "
                                + "; ".join(r["condition"] for r in rules) + ". Documents: "
                                + ", ".join(d[1] for d in documents) + "."},
        ],
    }


AADHAAR = ("identity", "Identity proof", "గుర్తింపు రుజువు")
INCOME = ("income", "Income certificate", "ఆదాయ ధృవీకరణ పత్రం")
RESIDENCE = ("residence", "Residence certificate", "నివాస ధృవీకరణ పత్రం")
BANK = ("bank", "Bank passbook (first page)", "బ్యాంక్ పాస్‌బుక్ (మొదటి పేజీ)")
STUDY = ("study", "Study certificate", "చదువు ధృవీకరణ పత్రం")
LAND = ("land", "Land ownership record", "భూమి యాజమాన్య రికార్డు")
AGE = ("age", "Age proof", "వయస్సు రుజువు")


def ap(sid):
    return rule(sid, 9, "state", "eq", "Andhra Pradesh",
                "Resident of Andhra Pradesh", "ఆంధ్రప్రదేశ్ నివాసి")


schemes = [
    scheme("demo-student", "State", "Andhra Pradesh", "education",
           "DEMO Student Scholarship Support", "డెమో విద్యార్థి స్కాలర్‌షిప్ సహాయం",
           "Sample fee support for students from low-income families.",
           "తక్కువ ఆదాయ కుటుంబాల విద్యార్థులకు నమూనా ఫీజు సహాయం.",
           "Sample tuition fee assistance.", "నమూనా ట్యూషన్ ఫీజు సహాయం.",
           "student scholarship college education fee",
           [rule("demo-student", 1, "occupation", "eq", "student",
                 "Applicant is a student", "దరఖాస్తుదారు విద్యార్థి"),
            rule("demo-student", 2, "age", "between", [16, 30],
                 "Age between 16 and 30", "వయస్సు 16 నుండి 30 మధ్య"),
            rule("demo-student", 3, "annual_income", "lte", 250000,
                 "Family income up to Rs 2,50,000 (sample limit)",
                 "కుటుంబ ఆదాయం రూ. 2,50,000 లోపు (నమూనా పరిమితి)"),
            ap("demo-student")],
           [AADHAAR, INCOME, RESIDENCE, STUDY, BANK]),
    scheme("demo-farmer", "State", "Andhra Pradesh", "agriculture",
           "DEMO Farmer Input Assistance", "డెమో రైతు పెట్టుబడి సహాయం",
           "Sample seasonal support for farmers.", "రైతులకు నమూనా సీజన్ సహాయం.",
           "Sample input cost support.", "నమూనా పెట్టుబడి ఖర్చు సహాయం.",
           "farmer crop agriculture farming",
           [rule("demo-farmer", 1, "occupation", "eq", "farmer",
                 "Applicant is a farmer", "దరఖాస్తుదారు రైతు"),
            rule("demo-farmer", 2, "age", "gte", 18, "Age 18 or above", "వయస్సు 18 లేదా ఎక్కువ"),
            ap("demo-farmer")],
           [AADHAAR, LAND, RESIDENCE, BANK]),
    scheme("demo-pension", "Central", "All India", "pension",
           "DEMO Senior Citizen Pension", "డెమో వృద్ధాప్య పెన్షన్",
           "Sample monthly pension for senior citizens.",
           "వృద్ధులకు నమూనా నెలవారీ పెన్షన్.",
           "Sample monthly pension.", "నమూనా నెలవారీ పెన్షన్.",
           "pension old age senior elderly",
           [rule("demo-pension", 1, "age", "gte", 60, "Age 60 or above",
                 "వయస్సు 60 లేదా ఎక్కువ"),
            rule("demo-pension", 2, "annual_income", "lte", 200000,
                 "Family income up to Rs 2,00,000 (sample limit)",
                 "కుటుంబ ఆదాయం రూ. 2,00,000 లోపు (నమూనా పరిమితి)")],
           [AADHAAR, AGE, INCOME, BANK]),
    scheme("demo-business", "Central", "All India", "business",
           "DEMO Women Enterprise Loan Support", "డెమో మహిళా వ్యాపార రుణ సహాయం",
           "Sample loan support for women starting a business.",
           "వ్యాపారం ప్రారంభించే మహిళలకు నమూనా రుణ సహాయం.",
           "Sample interest support on a business loan.",
           "వ్యాపార రుణంపై నమూనా వడ్డీ సహాయం.",
           "women business loan entrepreneur self employment",
           [rule("demo-business", 1, "gender", "eq", "female",
                 "Applicant is a woman", "దరఖాస్తుదారు మహిళ"),
            rule("demo-business", 2, "age", "between", [18, 55],
                 "Age between 18 and 55", "వయస్సు 18 నుండి 55 మధ్య")],
           [AADHAAR, AGE, BANK, RESIDENCE]),
    scheme("demo-health", "State", "Andhra Pradesh", "health",
           "DEMO Family Health Cover", "డెమో కుటుంబ ఆరోగ్య రక్షణ",
           "Sample hospital treatment cover for low-income families.",
           "తక్కువ ఆదాయ కుటుంబాలకు నమూనా ఆసుపత్రి చికిత్స రక్షణ.",
           "Sample cashless treatment cover.", "నమూనా నగదు రహిత చికిత్స రక్షణ.",
           "health hospital medical treatment insurance",
           [rule("demo-health", 1, "annual_income", "lte", 500000,
                 "Family income up to Rs 5,00,000 (sample limit)",
                 "కుటుంబ ఆదాయం రూ. 5,00,000 లోపు (నమూనా పరిమితి)"),
            ap("demo-health")],
           [AADHAAR, INCOME, RESIDENCE]),
]

out = Path(__file__).parent / "rules" / "demo_schemes.json"
out.write_text(json.dumps(schemes, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"Wrote {len(schemes)} demo schemes to {out}")
