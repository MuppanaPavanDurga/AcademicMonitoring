import google.generativeai as genai
from django.conf import settings
import json
import re
import logging

logger = logging.getLogger(__name__)

def get_gemini_response(prompt):
    model_name = 'gemini-flash-latest'
    
    genai.configure(api_key=settings.GEMINI_API_KEY)
    
    try:
        model = genai.GenerativeModel(model_name)
        response = model.generate_content(prompt)
        if response and response.text:
            return response.text
    except Exception as e:
        logger.error(f"Gemini Request Failed ({model_name}): {e}")
            
    return "{}"

def local_regex_fallback(query):
    """
    Fallback extractor using regex when Gemini is unavailable.
    Highly robust for common academic queries including number words.
    """
    data = {"intent": "student_lookup"}
    query = query.upper()
    
    # Pre-process number words (simple mapping for logic)
    number_map = {
        "ZERO": "0", "ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4",
        "FIVE": "5", "SIX": "6", "SEVEN": "7", "EIGHT": "8", "NINE": "9", "TEN": "10",
        "NO": "0", "NIL": "0"
    }
    
    # Replace number words with digits for regex matching
    for word, digit in number_map.items():
        query = re.sub(r"\b" + word + r"\b", digit, query)

    # Extract Department
    for dept in ["CSE", "ECE", "ME", "EEE", "CIVIL"]:
        if re.search(r"\b" + re.escape(dept) + r"\b", query):
            data["branch"] = dept
            break
            
    # Extract Section
    section_match = re.search(r"SECTION\s+([A-D])|([A-D])\s+SECTION", query)
    if section_match:
        data["section"] = section_match.group(1) or section_match.group(2)
    elif re.search(r"\b[A-D]\b", query):
        # Only extract if it's likely a section (e.g., following a branch or "Section")
        if any(x in query for x in ["SECTION", "SEC", "CSE", "ECE", "ME", "EEE", "CIVIL"]):
            match = re.search(r"\b([A-D])\b", query)
            if match: data["section"] = match.group(1)
        
    # Extract Gender
    if any(x in query for x in ["BOYS", "MALE", "MEN"]):
        data["gender"] = "Male"
    elif any(x in query for x in ["GIRLS", "FEMALE", "WOMEN"]):
        data["gender"] = "Female"
        
    # Extract Attendance
    att_val_match = re.search(r"(\d+)\s*%", query) or re.search(r"ATTENDANCE\s*(?:>|<|=)?\s*(\d+)", query)
    if "ATTENDANCE" in query:
        data["intent"] = "attendance_search"
        if att_val_match:
            data["attendance_value"] = int(att_val_match.group(1))
        
        if any(x in query for x in [">", "ABOVE", "GREATER", "MORE"]):
            data["attendance_operator"] = ">"
        elif any(x in query for x in ["<", "BELOW", "LESS", "UNDER"]):
            data["attendance_operator"] = "<"
        else:
            data["attendance_operator"] = ">" 

    # Extract Hallticket
    ht_match = re.search(r"([0-9]{2}[A-Z]{2}[0-9][A-Z][0-9]{2}[A-Z0-9]{2})", query)
    if ht_match:
        data["hallticket"] = ht_match.group(1)
        data["intent"] = "result_lookup"

    # Extract Semester
    sem_match = re.search(r"(?:SEM|SEMESTER|SEMSTER|SEMISTER)\s*([1-8])", query)
    if sem_match:
        data["semester"] = int(sem_match.group(1))

    # Extract Skill
    skill_match = re.search(r"\bHAS\s+SKILL\s+([A-Z0-9#\+]+)|\bSKILL\s+([A-Z0-9#\+]+)|([A-Z0-9#\+]+)\s+SKILL\b", query)
    if skill_match:
        data["skill"] = skill_match.group(1) or skill_match.group(2) or skill_match.group(3)
        data["intent"] = "skill_search"

    # Extract GPA
    gpa_match = re.search(r"(?:CGPA|GPA)\s*(?:ABOVE|BELOW|GREATER THAN|LESS THAN|MORE THAN|>=|<=|>|<|=)?\s*([0-9]+(?:\.[0-9]+)?)", query)
    if gpa_match:
        data["intent"] = "result_lookup"
        data["gpa_value"] = float(gpa_match.group(1))
        
        if any(x in query for x in [">", "ABOVE", "GREATER", "MORE", ">=="]):
            data["gpa_operator"] = ">"
        elif any(x in query for x in ["<", "BELOW", "LESS", "UNDER", "<="]):
            data["gpa_operator"] = "<"
        else:
            data["gpa_operator"] = ">"

    # Extract Backlogs
    backlog_match = re.search(r"(\d+)\s*(?:BACKLOG|SUPPLY|BACKLOGS|SUPPLIES)", query) or \
                    re.search(r"(?:BACKLOG|SUPPLY|BACKLOGS|SUPPLIES)\s*(?:>|<|=|ABOVE|BELOW|GREATER THAN|LESS THAN|MORE THAN|>=|<=)?\s*(\d+)", query)
    
    if "BACKLOG" in query or "SUPPLY" in query:
        data["intent"] = "backlog_query"
        if backlog_match:
            data["backlog_count"] = int(backlog_match.group(1))
        
        if any(x in query for x in [">", "ABOVE", "GREATER", "MORE"]):
            data["backlog_operator"] = ">"
        elif any(x in query for x in ["<", "BELOW", "LESS", "UNDER"]):
            data["backlog_operator"] = "<"
        else:
            # Default to > if specifically searching for counts, otherwise =
            data["backlog_operator"] = ">" if "MORE" in query or "ABOVE" in query else "="

    return data

    return data

# Local Cache to fulfill "Understanding the sentence ONCE"
EXTRACTION_CACHE = {}

def translate_query_to_filters(user_query):
    """
    Step 3: The Brain Step - Extracts structured intent and parameters from user query.
    Ensures Gemini is called only ONCE per unique sentence.
    """
    if not user_query:
        return {}
        
    # Check Cache First
    if user_query in EXTRACTION_CACHE:
        logger.info(f"Using cached NLP result for: {user_query}")
        return EXTRACTION_CACHE[user_query]

    schema_context = """
    Instruction: Return JSON ONLY. No preamble. No explanation.
    Schema: {{
        "intent": str (attendance_search|result_lookup|student_lookup|backlog_query|skill_search|failed_subject_lookup), 
        "branch": str, 
        "section": str, 
        "gender": str, 
        "hallticket": str, 
        "semester": int, 
        "skill": str, 
        "subject": str,
        "attendance_operator": str (>/</=), 
        "attendance_value": int, 
        "backlog_operator": str (>/</=), 
        "backlog_count": int,
        "gpa_operator": str (>/</=),
        "gpa_value": float
    }}
    
    Examples:
    "CSE A attendance < 75%" -> {{"intent": "attendance_search", "branch": "CSE", "section": "A", "attendance_operator": "<", "attendance_value": 75}}
    "Students with GPA > 8.5" -> {{"intent": "result_lookup", "gpa_operator": ">", "gpa_value": 8.5}}
    "Failed in Python" -> {{"intent": "failed_subject_lookup", "subject": "Python"}}
    "22ME1A05H1 Sem 2" -> {{"intent": "result_lookup", "hallticket": "22ME1A05H1", "semester": 2}}
    "Detention students" -> {{"intent": "attendance_search", "attendance_operator": "<", "attendance_value": 75}}
    "students with 2 backlogs" -> {{"intent": "backlog_query", "backlog_operator": "=", "backlog_count": 2}}
    "no backlogs" -> {{"intent": "backlog_query", "backlog_operator": "=", "backlog_count": 0}}

    Query: "{}"
    """
    
    try:
        # Try AI First
        prompt = schema_context.format(user_query)
        raw_response = get_gemini_response(prompt)
        
        if raw_response and len(raw_response) > 5:
            cleaned_response = re.sub(r'```json\s*|\s*```', '', raw_response).strip()
            json_match = re.search(r'\{.*\}', cleaned_response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group(0))
                # Map detention specifically if not already set
                if "detention" in user_query.lower() and data.get("intent") == "attendance_search":
                    data["attendance_operator"] = "<"
                    data["attendance_value"] = 75
                
                if data.get("intent") and data.get("intent") != "unknown":
                    EXTRACTION_CACHE[user_query] = data
                    return data
    except Exception:
        pass

    # High Reliability Fallback
    fallback_data = local_regex_fallback(user_query)
    # Add detention logic to fallback too
    if "DETENTION" in user_query.upper():
        fallback_data["intent"] = "attendance_search"
        fallback_data["attendance_operator"] = "<"
        fallback_data["attendance_value"] = 75
    
    EXTRACTION_CACHE[user_query] = fallback_data
    return fallback_data
