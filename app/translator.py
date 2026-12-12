"""Plain-language multilingual formatter (English, Hindi, Odia, Bengali)."""

from __future__ import annotations

from typing import Any

SUPPORTED_LANGUAGES = {"en", "hi", "or", "bn"}

_TEMPLATES: dict[str, dict[str, str]] = {
    "VERIFICATION_APPROVED": {
        "en": "Verified via registry APIs ({masked_id}). Eligible for {eligible_count} scholarship(s): {eligible_names}. No document upload needed.",
        "hi": "रजिस्ट्री API से सत्यापन सफल ({masked_id})। आप {eligible_count} छात्रवृत्ति के पात्र हैं: {eligible_names}। दस्तावेज़ अपलोड की ज़रूरत नहीं।",
        "or": "ରେଜିଷ୍ଟ୍ରି API ରୁ ଯାଞ୍ଚ ସଫଳ ({masked_id})। ଆପଣ {eligible_count}ଟି ବୃତ୍ତି ପାଇଁ ଯୋଗ୍ୟ: {eligible_names}। କୌଣସି ଅପଲୋଡ୍ ଦରକାର ନାହିଁ।",
        "bn": "রেজিস্ট্রি API থেকে যাচাই সফল ({masked_id})। আপনি {eligible_count}টি বৃত্তির জন্য যোগ্য: {eligible_names}। কোনো নথি আপলোড লাগবে না।",
    },
    "VERIFICATION_ACTION_NEEDED": {
        "en": "Almost eligible ({masked_id}): {primary_reason}. Update before {deadline} or add to Timely Alerts.",
        "hi": "लगभग पात्र ({masked_id}): {primary_reason}। {deadline} से पहले सुधार करें या टाइमली अलर्ट में जोड़ें।",
        "or": "ପ୍ରାୟ ଯୋଗ୍ୟ ({masked_id}): {primary_reason}। {deadline} ପୂର୍ବରୁ ସଂଶୋଧନ କରନ୍ତୁ କିମ୍ବା ଟାଇମଲି ଆଲର୍ଟରେ ଯୋଡ଼ନ୍ତୁ।",
        "bn": "প্রায় যোগ্য ({masked_id}): {primary_reason}। {deadline}-এর আগে আপডেট করুন বা টাইমলি অ্যালার্টে যোগ করুন।",
    },
    "VERIFICATION_MISMATCH": {
        "en": "Field mismatch on {wrong_field} (Name Match Score: {name_match_score}%). Flagged only that field for human officer review—no auto-rejection.",
        "hi": "{wrong_field} में अंतर मिला (नाम मिलान स्कोर: {name_match_score}%)। केवल इस फ़ील्ड को अधिकारी समीक्षा के लिए भेजा गया है—स्वचालित अस्वीकृति नहीं।",
        "or": "{wrong_field} ରେ ପାର୍ଥକ୍ୟ ଅଛି (ନାମ ମେଳ ସ୍କୋର: {name_match_score}%)। କେବଳ ଏହି ତଥ୍ୟକୁ ଅଧିକାରୀଙ୍କ ସମୀକ୍ଷା ପାଇଁ ପଠାଯାଇଛି।",
        "bn": "{wrong_field}-এ অমিল পাওয়া গেছে (নাম মিলের স্কোর: {name_match_score}%)। শুধু এই অংশটি মানব পর্যালোচনার জন্য পাঠানো হয়েছে।",
    },
    "VERIFICATION_PENDING": {
        "en": "Verification pending: registry API timed out. Your tracking ID is safely saved; retry without creating a duplicate.",
        "hi": "सत्यापन लंबित: रजिस्ट्री API धीमा है। आपकी ट्रैकिंग आईडी सुरक्षित है; बिना डुप्लिकेट के पुनः प्रयास करें।",
        "or": "ଯାଞ୍ଚ ବିଳମ୍ବିତ: ରେଜିଷ୍ଟ୍ରି API ସମୟ ନେଉଛି। ଆପଣଙ୍କ ଟ୍ରାକିଂ ଆଇଡି ସୁରକ୍ଷିତ ଅଛି; ପୁଣି ଚେଷ୍ଟା କରନ୍ତୁ।",
        "bn": "যাচাই মুলতুবি: রেজিস্ট্রি API সাড়া দিচ্ছে না। আপনার ট্র্যাকিং আইডি সুরক্ষিত আছে; ডুপ্লিকেট ছাড়াই আবার চেষ্টা করুন।",
    },
    "LOW_CONFIDENCE": {
        "en": "Could not confirm details with high confidence. Routed to a human officer for safe review.",
        "hi": "विवरण की पूरी पुष्टि नहीं हो सकी। सुरक्षित जांच के लिए मानव अधिकारी को भेजा गया है।",
        "or": "ତଥ୍ୟ ସମ୍ପୂର୍ଣ୍ଣ ନିଶ୍ଚିତ ହୋଇପାରିଲା ନାହିଁ। ସୁରକ୍ଷିତ ଯାଞ୍ଚ ପାଇଁ ଅଧିକାରୀଙ୍କୁ ପଠାଯାଇଛି।",
        "bn": "তথ্য নিশ্চিত করা যায়নি। নিরাপদ পর্যালোচনার জন্য মানব কর্মকর্তার কাছে পাঠানো হয়েছে।",
    },
    "COMPLAINT_ROUTED": {
        "en": "Complaint routed to {department_name} (Helpline: {helpline}, SLA: {sla_hours}h).",
        "hi": "शिकायत {department_name} को भेज दी गई है (हेल्पलाइन: {helpline}, समय सीमा: {sla_hours} घंटे)।",
        "or": "ଅଭିଯୋଗ {department_name} କୁ ପଠାଯାଇଛି (ହେଲ୍ପଲାଇନ୍: {helpline}, ସମୟ ସୀମା: {sla_hours} ଘଣ୍ଟା)।",
        "bn": "অভিযোগ {department_name}-এ পাঠানো হয়েছে (হেল্পলাইন: {helpline}, সময়সীমা: {sla_hours} ঘণ্টা)।",
    },
    "COMPLAINT_DEPT_VERIFIED": {
        "en": "{department_name} verified and acknowledged your complaint. Field team is resolving it (Helpline: {helpline}).",
        "hi": "{department_name} ने आपकी शिकायत सत्यापित कर ली है और फील्ड टीम कार्रवाई कर रही है (हेल्पलाइन: {helpline})।",
        "or": "{department_name} ଆପଣଙ୍କ ଅଭିଯୋଗ ଯାଞ୍ଚ କରି ଗ୍ରହଣ କରିଛି ଏବଂ କାର୍ଯ୍ୟାନୁଷ୍ଠାନ ଜାରି ଅଛି (ହେଲ୍ପଲାଇନ୍: {helpline})।",
        "bn": "{department_name} আপনার অভিযোগ যাচাই ও গ্রহণ করেছে এবং সমাধানের কাজ চলছে (হেল্পলাইন: {helpline})।",
    },
    "COMPLAINT_RESOLVED": {
        "en": "Resolved and verified with {department_name}. Your complaint is now completed.",
        "hi": "{department_name} द्वारा शिकायत का समाधान और सत्यापन पूरा हो गया है।",
        "or": "{department_name} ଦ୍ୱାରା ଅଭିଯୋଗର ସମାଧାନ ଓ ଯାଞ୍ଚ ସମ୍ପୂର୍ଣ୍ଣ ହୋଇଛି।",
        "bn": "{department_name} দ্বারা আপনার অভিযোগের সমাধান ও যাচাই সম্পন্ন হয়েছে।",
    },
    "COMPLAINT_CLARIFY": {
        "en": "{clarification_question} Saved in {department_name} so your complaint is never lost.",
        "hi": "{clarification_question} आपकी शिकायत {department_name} में सुरक्षित है।",
        "or": "{clarification_question} ଆପଣଙ୍କ ଅଭିଯୋଗ {department_name} ରେ ସୁରକ୍ଷିତ ଅଛି।",
        "bn": "{clarification_question} আপনার অভিযোগ {department_name}-এ সুরক্ষিত আছে।",
    },
    "CONSENT_WITHDRAWN": {
        "en": "Consent withdrawn. All checks stopped and personal data access revoked.",
        "hi": "सहमति वापस ले ली गई है। सभी जांच रोक दी गई हैं और डेटा एक्सेस रद्द है।",
        "or": "ସମ୍ମତି ପ୍ରତ୍ୟାହାର କରାଯାଇଛି। ସମସ୍ତ ଯାଞ୍ଚ ବନ୍ଦ ହୋଇଛି।",
        "bn": "সম্মতি প্রত্যাহার করা হয়েছে। সমস্ত যাচাই বন্ধ করা হয়েছে।",
    },
    "HUMAN_APPROVED": {
        "en": "Approved by human officer. Note: {officer_note}",
        "hi": "मानव अधिकारी द्वारा स्वीकृत। टिप्पणी: {officer_note}",
        "or": "ଅଧିକାରୀଙ୍କ ଦ୍ୱାରା ଅନୁମୋଦିତ। ମନ୍ତବ୍ୟ: {officer_note}",
        "bn": "কর্মকর্তা দ্বারা অনুমোদিত। মন্তব্য: {officer_note}",
    },
    "HUMAN_REJECTED": {
        "en": "Reviewed and closed by human officer. Reason: {officer_note}",
        "hi": "मानव अधिकारी द्वारा समीक्षा कर बंद किया गया। कारण: {officer_note}",
        "or": "ଅଧିକାରୀଙ୍କ ଦ୍ୱାରା ସମୀକ୍ଷା କରି ବନ୍ଦ କରାଯାଇଛି। କାରଣ: {officer_note}",
        "bn": "কর্মকর্তা দ্বারা পর্যালোচনা করে বন্ধ করা হয়েছে। কারণ: {officer_note}",
    },
    "OCR_FALLBACK_REVIEW": {
        "en": "Digital record missing. Forgiving OCR extracted draft details and routed safely to a human officer for review.",
        "hi": "डिजिटल रिकॉर्ड नहीं मिला। OCR फॉलबैक ने विवरण पढ़कर अधिकारी समीक्षा के लिए सुरक्षित भेज दिया है।",
        "or": "ଡିଜିଟାଲ୍ ରେକର୍ଡ ମିଳିଲା ନାହିଁ। OCR ଫଲବ୍ୟାକ୍ ତଥ୍ୟ ପଢ଼ି ଅଧିକାରୀଙ୍କ ସମୀକ୍ଷା ପାଇଁ ପଠାଇଛି।",
        "bn": "ডিজিটাল রেকর্ড পাওয়া যায়নি। OCR ফলব্যাক তথ্য পড়ে মানব কর্মকর্তার পর্যালোচনার জন্য পাঠিয়েছে।",
    },
}


def format_message(reason_code: str, language: str = "en", details: dict[str, Any] | None = None) -> str:
    """Render a plain-language message in English, Hindi, Odia, or Bengali."""
    lang = language if language in SUPPORTED_LANGUAGES else "en"
    tpl_map = _TEMPLATES.get(reason_code)
    if not tpl_map:
        return f"Status updated ({reason_code})."
    tpl = tpl_map.get(lang, tpl_map["en"])
    ctx = {
        "masked_id": "****",
        "eligible_count": 0,
        "eligible_names": "None",
        "primary_reason": "Check details",
        "deadline": "2026-12-31",
        "wrong_field": "name",
        "input_name": "",
        "registry_name": "",
        "name_match_score": 0,
        "department_name": "District Triage Desk",
        "helpline": "181",
        "sla_hours": 24,
        "clarification_question": "Please confirm your area/PIN code.",
        "officer_note": "Reviewed.",
        **(details or {}),
    }
    try:
        return tpl.format(**ctx)
    except KeyError:
        return tpl
