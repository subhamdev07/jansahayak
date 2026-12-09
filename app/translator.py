"""Plain-language regional translator (English, Hindi, Odia) for HaqSetu.

Converts bureaucratic verification codes and deadlines into simple, jargon-free
messages for citizens, SMS/USSD users, and assisted CSC operators.
"""

from __future__ import annotations

from typing import Any

SUPPORTED_LANGUAGES = {"en", "hi", "or", "bn"}

_MESSAGES: dict[str, dict[str, str]] = {
    "ELIGIBLE_VERIFIED": {
        "en": "Good news! All records matched via APIs. You are eligible for {scheme_name}. No document upload needed. Apply before {deadline}.",
        "hi": "शुभ समाचार! आपके सभी रिकॉर्ड API से सत्यापित हो गए हैं। आप {scheme_name} के लिए पात्र हैं। दस्तावेज़ अपलोड करने की ज़रूरत नहीं है। अंतिम तिथि: {deadline}।",
        "or": "ଶୁଭ ଖବର! ଆପଣଙ୍କର ସମସ୍ତ ତଥ୍ୟ API ମାଧ୍ୟମରେ ଯାଞ୍ଚ ହୋଇସାରିଛି। ଆପଣ {scheme_name} ପାଇଁ ଯୋଗ୍ୟ ଅଟନ୍ତି। କୌଣସି କାଗଜପତ୍ର ଅପଲୋଡ୍ ଦରକାର ନାହିଁ। ଶେଷ ତାରିଖ: {deadline}।",
    },
    "API_TIMEOUT": {
        "en": "Verification pending: state registry network is slow. Your request is safely saved (no duplicate needed). Please retry or check status shortly.",
        "hi": "सत्यापन लंबित है: राज्य पोर्टल नेटवर्क धीमा है। आपका अनुरोध सुरक्षित है (दोबारा आवेदन की ज़रूरत नहीं)। कृपया थोड़ी देर बाद स्थिति जांचें।",
        "or": "ଯାଞ୍ଚ ବିଳମ୍ବିତ: ସରକାରୀ ପୋର୍ଟାଲ୍ ନେଟୱାର୍କ ଧୀର ଅଛି। ଆପଣଙ୍କ ଅନୁରୋଧ ସୁରକ୍ଷିତ ଅଛି (ପୁଣି ଆବେଦନ ଦରକାର ନାହିଁ)। କିଛି ସମୟ ପରେ ସ୍ଥିତି ଦେଖନ୍ତୁ।",
    },
    "LOW_CONFIDENCE_INPUT": {
        "en": "We could not confirm your details with high certainty. Sent to a human officer for safe review—no automatic rejection.",
        "hi": "हम आपके विवरण की पूरी पुष्टि नहीं कर सके। सुरक्षित जांच के लिए मानव अधिकारी को भेजा गया है—कोई स्वचालित अस्वीकृति नहीं।",
        "or": "ଆପଣଙ୍କ ତଥ୍ୟ ସମ୍ପୂର୍ଣ୍ଣ ନିଶ୍ଚିତ ହୋଇପାରିଲା ନାହିଁ। ସୁରକ୍ଷିତ ଯାଞ୍ଚ ପାଇଁ ଅଧିକାରୀଙ୍କ ନିକଟକୁ ପଠାଯାଇଛି—ସ୍ୱୟଂଚାଳିତ ନାକଚ ହେବ ନାହିଁ।",
    },
    "NAME_MISMATCH": {
        "en": "Name spelling differs from registry ({input_name} vs {registry_name}). Flagged only the name field for human officer review before any decision.",
        "hi": "नाम की वर्तनी रिकॉर्ड से अलग है ({input_name} बनाम {registry_name})। केवल नाम फ़ील्ड को अधिकारी समीक्षा के लिए भेजा गया है।",
        "or": "ନାମର ବନାନ ରେକର୍ଡ ସହିତ ମିଳୁନାହିଁ ({input_name} ବନାମ {registry_name})। କେବଳ ନାମ ଯାଞ୍ଚ ପାଇଁ ଅଧିକାରୀଙ୍କ ନିକଟକୁ ପଠାଯାଇଛି।",
    },
    "NAME_INITIAL_PARTIAL_MATCH": {
        "en": "Middle name/initial differs ({input_name} vs {registry_name}). Routed to human officer for quick confirmation instead of rejecting.",
        "hi": "मध्य नाम/प्रारंभिक अक्षर अलग है ({input_name} बनाम {registry_name})। अस्वीकार करने के बजाय अधिकारी की पुष्टि के लिए भेजा गया है।",
        "or": "ମଝି ନାମ/ଅକ୍ଷରରେ ସାମାନ୍ୟ ପାର୍ଥକ୍ୟ ଅଛି ({input_name} ବନାମ {registry_name})। ନାକଚ ନ କରି ଅଧିକାରୀଙ୍କ ଯାଞ୍ଚ ପାଇଁ ପଠାଯାଇଛି।",
    },
    "MISSING_CERTIFICATE": {
        "en": "Action needed: {missing_list} is not active in the registry. Renew it before {deadline} or visit a CSC assisted desk.",
        "hi": "कार्रवाई आवश्यक: रिकॉर्ड में {missing_list} सक्रिय नहीं है। {deadline} से पहले नवीनीकरण करें या CSC केंद्र की मदद लें।",
        "or": "ପଦକ୍ଷେପ ଆବଶ୍ୟକ: ରେକର୍ଡରେ {missing_list} ସକ୍ରିୟ ନାହିଁ। {deadline} ପୂର୍ବରୁ ନବୀକରଣ କରନ୍ତୁ କିମ୍ବା CSC ସହାୟତା କେନ୍ଦ୍ରକୁ ଯାଆନ୍ତୁ।",
    },
    "INCOME_ABOVE_LIMIT": {
        "en": "Registry shows annual income ₹{annual_income} (limit ₹{max_allowed}). Sent to human officer before any final rejection. Eligible alternate: {recommended_scheme}.",
        "hi": "रिकॉर्ड में वार्षिक आय ₹{annual_income} है (सीमा ₹{max_allowed})। अंतिम निर्णय से पहले मानव अधिकारी को भेजा गया है। वैकल्पिक योजना: {recommended_scheme}।",
        "or": "ରେକର୍ଡରେ ବାର୍ଷିକ ଆୟ ₹{annual_income} ଅଛି (ସୀମା ₹{max_allowed})। ଚୂଡ଼ାନ୍ତ ନିଷ୍ପତ୍ତି ପୂର୍ବରୁ ଅଧିକାରୀଙ୍କ ନିକଟକୁ ପଠାଯାଇଛି। ବିକଳ୍ପ ଯୋଜନା: {recommended_scheme}।",
    },
    "RECORD_NOT_FOUND": {
        "en": "Student ID {applicant_id} was not found in the digital registry. Escalated to human officer to verify offline records.",
        "hi": "छात्र आईडी {applicant_id} डिजिटल रिकॉर्ड में नहीं मिली। ऑफलाइन रिकॉर्ड जांच के लिए अधिकारी को भेजा गया है।",
        "or": "ଛାତ୍ର ଆଇଡି {applicant_id} ଡିଜିଟାଲ୍ ରେକର୍ଡରେ ମିଳିଲା ନାହିଁ। ଅଫଲାଇନ୍ ରେକର୍ଡ ଯାଞ୍ଚ ପାଇଁ ଅଧିକାରୀଙ୍କ ନିକଟକୁ ପଠାଯାଇଛି।",
    },
    "CONSENT_WITHDRAWN": {
        "en": "Consent withdrawn. All registry checks stopped and personal data access has been revoked.",
        "hi": "सहमति वापस ले ली गई है। सभी रिकॉर्ड जांच रोक दी गई है और डेटा एक्सेस रद्द कर दिया गया है।",
        "or": "ସମ୍ମତି ପ୍ରତ୍ୟାହାର କରାଯାଇଛି। ସମସ୍ତ ତଥ୍ୟ ଯାଞ୍ଚ ବନ୍ଦ ହୋଇଛି ଏବଂ ଡାଟା ଆକ୍ସେସ୍ ରଦ୍ଦ କରାଯାଇଛି।",
    },
    "HUMAN_APPROVED": {
        "en": "Approved by human officer. You are cleared for the scholarship—no further uploads required.",
        "hi": "मानव अधिकारी द्वारा स्वीकृत। आप छात्रवृत्ति के लिए पात्र हैं—अब कोई अपलोड आवश्यक नहीं है।",
        "or": "ଅଧିକାରୀଙ୍କ ଦ୍ୱାରା ଅନୁମୋଦିତ। ଆପଣ ବୃତ୍ତି ପାଇଁ ଯୋଗ୍ୟ—ଆଉ କୌଣସି ଅପଲୋଡ୍ ଦରକାର ନାହିଁ।",
    },
    "HUMAN_REJECTED": {
        "en": "Reviewed and closed by human officer. Reason: {officer_note}",
        "hi": "मानव अधिकारी द्वारा समीक्षा कर बंद किया गया। कारण: {officer_note}",
        "or": "ଅଧିକାରୀଙ୍କ ଦ୍ୱାରା ସମୀକ୍ଷା କରି ବନ୍ଦ କରାଯାଇଛି। କାରଣ: {officer_note}",
    },
    "GRIEVANCE_ROUTED": {
        "en": "Complaint routed to {department_name} (Helpline: {helpline}, SLA: {sla_hours}h). Track with ID {tracking_id}.",
        "hi": "शिकायत {department_name} को भेज दी गई है (हेल्पलाइन: {helpline}, समय सीमा: {sla_hours} घंटे)। ट्रैकिंग आईडी: {tracking_id}।",
        "or": "ଅଭିଯୋଗ {department_name} କୁ ପଠାଯାଇଛି (ହେଲ୍ପଲାଇନ୍: {helpline}, ସମୟ ସୀମା: {sla_hours} ଘଣ୍ଟା)। ଟ୍ରାକିଂ ଆଇଡି: {tracking_id}।",
        "bn": "অভিযোগ {department_name}-এ পাঠানো হয়েছে (হেল্পলাইন: {helpline}, সময়সীমা: {sla_hours} ঘণ্টা)। ট্র্যাকিং আইডি: {tracking_id}।",
    },
    "GRIEVANCE_HUMAN_TRIAGE": {
        "en": "Complaint is ambiguous or mentions multiple issues; routed to {department_name} for human triage—no auto-closure.",
        "hi": "शिकायत स्पष्ट नहीं है या एक से अधिक समस्याएं हैं; मानव समीक्षा के लिए {department_name} को भेजा गया है।",
        "or": "ଅଭିଯୋଗ ସ୍ପଷ୍ଟ ନୁହେଁ କିମ୍ବା ଏକାଧିକ ସମସ୍ୟା ଅଛି; ମାନବ ସମୀକ୍ଷା ପାଇଁ {department_name} କୁ ପଠାଯାଇଛି।",
        "bn": "অভিযোগটি অস্পষ্ট বা একাধিক বিষয় রয়েছে; মানব পর্যালোচনার জন্য {department_name}-এ পাঠানো হয়েছে।",
    },
    "GRIEVANCE_CLARIFY_AREA": {
        "en": "Multiple departments serve this district. Enter your 6-digit PIN code or select Urban (home tap) vs Rural (handpump). Sent to {department_name} so your complaint is not lost.",
        "hi": "इस ज़िले में एक से अधिक विभाग हैं। अपना 6-अंकों का PIN कोड डालें या शहरी (घर का नल) / ग्रामीण (हैंडपंप) चुनें। आपकी शिकायत {department_name} में सुरक्षित है।",
        "or": "ଏହି ଜିଲ୍ଲାରେ ଏକାଧିକ ବିଭାଗ ଅଛି। ଆପଣଙ୍କ 6-ଅଙ୍କ PIN କୋଡ୍ ଦିଅନ୍ତୁ କିମ୍ବା ସହରୀ (ଘର ନଳ) / ଗ୍ରାମୀଣ (ନଳକୂପ) ବାଛନ୍ତୁ। ଅଭିଯୋଗ {department_name} ରେ ସୁରକ୍ଷିତ ଅଛି।",
        "bn": "এই জেলায় একাধিক দপ্তর রয়েছে। আপনার ৬-অঙ্কের পিন কোড দিন অথবা শহর (বাড়ির কল) / গ্রামীণ (নলকূপ) নির্বাচন করুন। আপনার অভিযোগ {department_name}-এ সুরক্ষিত আছে।",
    },
    "UNKNOWN_SCHEME": {
        "en": "Selected scheme is not recognized. Please choose a valid Odisha scholarship scheme.",
        "hi": "चयनित योजना मान्य नहीं है। कृपया सही ओडिशा छात्रवृत्ति योजना चुनें।",
        "or": "ବଛାଯାଇଥିବା ଯୋଜନା ମାନ୍ୟ ନୁହେଁ। ଦୟାକରି ସଠିକ୍ ଓଡ଼ିଶା ବୃତ୍ତି ଯୋଜନା ବାଛନ୍ତୁ।",
    },
}


def format_plain_message(
    reason_code: str,
    language: str = "en",
    details: dict[str, Any] | None = None,
) -> str:
    """Return a plain-language explanation in English, Hindi, or Odia."""
    lang = language if language in SUPPORTED_LANGUAGES else "en"
    template_map = _MESSAGES.get(reason_code)
    if not template_map:
        return f"Status updated ({reason_code})."

    template = template_map.get(lang, template_map["en"])
    ctx = dict(details or {})
    if "missing_certificates" in ctx and "missing_list" not in ctx:
        ctx["missing_list"] = ", ".join(ctx["missing_certificates"])
    ctx.setdefault("scheme_name", "Odisha Scholarship")
    ctx.setdefault("deadline", "2026-12-31")
    ctx.setdefault("input_name", "")
    ctx.setdefault("registry_name", "")
    ctx.setdefault("annual_income", "")
    ctx.setdefault("max_allowed", "")
    ctx.setdefault("applicant_id", "")
    ctx.setdefault("missing_list", "Certificate")
    ctx.setdefault("officer_note", "Eligibility criteria not met.")
    ctx.setdefault("recommended_scheme", "None")
    ctx.setdefault("department_name", "District Grievance Cell")
    ctx.setdefault("helpline", "181")
    ctx.setdefault("sla_hours", 48)
    ctx.setdefault("tracking_id", "")

    try:
        return template.format(**ctx)
    except KeyError:
        return template
