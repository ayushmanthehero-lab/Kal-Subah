"""Amazon Bedrock (Amazon Ergo-1.0) client and grounded parent assistant."""
from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .settings import Settings

logger = logging.getLogger(__name__)

DEFAULT_ERGO_MODEL_ID = "global.amazon.ergo-1.0"
IST = ZoneInfo("Asia/Kolkata")
REGION_RE = re.compile(r"^[a-z]{2}(?:-[a-z]+)+-[0-9]+$")
_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"bedrock-api-key-[A-Za-z0-9+/=._-]+", re.I), "[REDACTED_KEY]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9+/=._-]{8,}", re.I), "Bearer [REDACTED]"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:[0-9]{0,12}:[^\s\"',]+", re.I), "[REDACTED_ARN]"),
    (re.compile(r"\b\d{12}\b"), "[REDACTED_ACCOUNT]"),
]


def scrub_sensitive(text: str) -> str:
    cleaned = str(text or "")
    for pattern, repl in _SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned[:240]


def is_ergo_model(model_id: str) -> bool:
    return "ergo" in (model_id or "").lower()


def effective_model_id(config: Settings) -> str:
    if config.bedrock_model_id:
        return config.bedrock_model_id.strip()
    if os.getenv("AWS_BEARER_TOKEN_BEDROCK", "").strip():
        return DEFAULT_ERGO_MODEL_ID
    return ""


def bedrock_auth_mode(config: Settings) -> str:
    if os.getenv("AWS_BEARER_TOKEN_BEDROCK", "").strip():
        return "api_key"
    if config.aws:
        return "iam_role"
    if effective_model_id(config):
        return "aws_credentials"
    return "unconfigured"


def _extract_converse_text(response: dict[str, Any]) -> str:
    parts = response.get("output", {}).get("message", {}).get("content", [])
    return "".join(part.get("text", "") for part in parts if isinstance(part, dict) and "text" in part).strip()


def _converse_via_bearer_http(
    model_id: str,
    region: str,
    token: str,
    system_prompt: str,
    user_prompt: str,
    inference_config: dict[str, Any],
    read_timeout: int,
) -> dict[str, Any]:
    """Direct HTTPS Converse call using AWS_BEARER_TOKEN_BEDROCK when boto3 is unavailable."""
    if not REGION_RE.fullmatch(region):
        raise ValueError("Invalid AWS Bedrock region")
    encoded_model = urllib.parse.quote(model_id, safe="")
    url = f"https://bedrock-runtime.{region}.amazonaws.com/model/{encoded_model}/converse"
    body = json.dumps(
        {
            "system": [{"text": system_prompt}],
            "messages": [{"role": "user", "content": [{"text": user_prompt}]}],
            "inferenceConfig": inference_config,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=read_timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:300]
            parsed = json.loads(err_body)
            detail = parsed.get("message") or parsed.get("Message") or f"HTTP {exc.code}"
        except Exception:
            detail = f"HTTP {exc.code}"
        raise RuntimeError(f"Amazon Bedrock request failed ({exc.code}): {scrub_sensitive(detail)}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Could not reach Amazon Bedrock endpoint") from exc


def converse_bedrock(
    system_prompt: str,
    user_prompt: str,
    config: Settings,
    *,
    max_tokens: int = 8192,
    read_timeout: int = 60,
    single_attempt: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Invoke Amazon Bedrock Converse API with Amazon Ergo-1.0 compatibility.

    Key Ergo-1.0 rules handled automatically:
    - Uses cross-Region inference profile (e.g. global.amazon.ergo-1.0 / us.amazon.ergo-1.0).
    - Omits `temperature` for Ergo models (Ergo rejects temperature with ValidationException).
    - Ensures `maxTokens >= 8192` for Ergo models because mandatory reasoning uses the output budget.
    - Safely skips `reasoningContent` blocks when reading text output.
    - Supports both boto3 (IAM / AWS profile / AWS_BEARER_TOKEN_BEDROCK) and bearer-token HTTPS fallback.
    """
    model_id = effective_model_id(config)
    if not model_id:
        raise RuntimeError("Amazon Bedrock is not configured. Set BEDROCK_MODEL_ID or AWS_BEARER_TOKEN_BEDROCK.")
    region = (config.bedrock_region or config.region or "ap-south-1").strip()
    if not REGION_RE.fullmatch(region):
        raise ValueError("Invalid BEDROCK_REGION value")

    ergo = is_ergo_model(model_id)
    inference_config: dict[str, Any] = {"maxTokens": max(max_tokens, 8192) if ergo else max_tokens}
    if not ergo:
        inference_config["temperature"] = 0

    bearer_token = os.getenv("AWS_BEARER_TOKEN_BEDROCK", "").strip()

    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        if bearer_token:
            raw = _converse_via_bearer_http(
                model_id, region, bearer_token, system_prompt, user_prompt, inference_config, read_timeout
            )
            return _extract_converse_text(raw), raw.get("usage", {})
        raise RuntimeError("boto3 is required for IAM-authenticated Bedrock calls. Install backend/requirements.txt.")

    # Bound synchronous parent calls inside the HTTP API integration timeout.
    quick = config.aws and read_timeout <= 45
    bounded = quick or single_attempt
    client = boto3.client(
        "bedrock-runtime",
        region_name=region,
        config=Config(connect_timeout=2 if quick else 5, read_timeout=min(15,read_timeout) if quick else read_timeout, retries={"total_max_attempts": 1 if bounded else 2, "mode": "standard"}),
    )

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            response = client.converse(
                modelId=model_id,
                system=[{"text": system_prompt}],
                messages=[{"role": "user", "content": [{"text": user_prompt}]}],
                inferenceConfig=inference_config,
            )
            return _extract_converse_text(response), response.get("usage", {})
        except Exception as exc:
            last_exc = exc
            name = type(exc).__name__
            if not bounded and attempt == 0 and ("Throttling" in name or "ThrottlingException" in str(exc)):
                time.sleep(2.0)
                continue
            raise
    assert last_exc is not None
    raise last_exc


# ---------------------------------------------------------------------------
# Natural-language parsing + deterministic grounding for the Parent Assistant
# ---------------------------------------------------------------------------

_GRADE_PATTERNS: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"\bnursery\b", re.I), -2),
    (re.compile(r"\b(?:kg|k\.g\.|kindergarten|prep)\b", re.I), -1),
]
_CLASS_NUM_RE = re.compile(
    r"\b(?:class|grade|std|standard|cls)\s*[-:]?\s*(1[0-2]|[1-9])\b|\b(1[0-2]|[1-9])(?:st|nd|rd|th)\s*(?:class|grade|std)\b",
    re.I,
)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_EXAM_RE = re.compile(r"\b(exam|exams|examination|test|pariksha|board\s*exam|practical)\b", re.I)

def _ist_today() -> date:
    return datetime.now(IST).date()


def _parse_date(question: str, default_date: str | None) -> str:
    match = _ISO_DATE_RE.search(question)
    if match:
        return date.fromisoformat(match.group(1)).isoformat()
    q = question.lower()
    today = _ist_today()
    month=r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    day=r"(\d{1,2})(?:st|nd|rd|th)?"
    named=list(re.finditer(r"\b(?:"+day+r"\s+("+month+r")|("+month+r")\s+"+day+r")(?:,?\s+(20\d\d))?\b",q))
    if len(named)>1:
        raise ValueError("Please check one date at a time.")
    if named:
        m=named[0]
        mo="jan feb mar apr may jun jul aug sep oct nov dec".split().index((m[2] or m[3])[:3])+1
        result=date(int(m[5] or today.year),mo,int(m[1] or m[4]))
        if not m[5] and result<today:
            result=result.replace(year=today.year+1)
        return result.isoformat()
    if re.search(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)(?:uary|ruary|ch|il|e|y|ust|tember|ober|ember)?\s+\d", q):
        raise ValueError("Choose the date on the calendar or use YYYY-MM-DD.")
    if any(w in q for w in ("day after tomorrow", "parso")):
        return (today + timedelta(days=2)).isoformat()
    if re.search(r"\b(today|aaj|this morning)\b", q):
        return today.isoformat()
    if re.search(r"\b(tomorrow|kal|next morning|kal subah)\b", q):
        return (today + timedelta(days=1)).isoformat()
    weekdays=re.findall(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",q)
    if len(weekdays)>1:
        raise ValueError("Ask about one weekday at a time.")
    if weekdays:
        target="monday tuesday wednesday thursday friday saturday sunday".split().index(weekdays[0])
        offset=(target-today.weekday())%7
        if not offset and "next " in q:
            offset=7
        return (today+timedelta(days=offset)).isoformat()
    if default_date and re.fullmatch(r"\d{4}-\d{2}-\d{2}", default_date):
        return date.fromisoformat(default_date).isoformat()
    return (today + timedelta(days=1)).isoformat()


def _parse_grades(question: str) -> list[int]:
    found: list[int] = []
    for pattern, grade in _GRADE_PATTERNS:
        if pattern.search(question) and grade not in found:
            found.append(grade)
    from .class_review import number
    for token in re.findall(r"\b(?:class|grade|std|cls)\s*[-:]?\s*(XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)\b",question,re.I):
        g=number(token)
        if g not in found:
            found.append(g)
    for m in _CLASS_NUM_RE.finditer(question):
        raw = m.group(1) or m.group(2)
        if raw:
            g = int(raw)
            if -2 <= g <= 12 and g not in found:
                found.append(g)
    for group in re.finditer(r"\b(?:class(?:es)?|grades?|std|cls)\s*[:\-]?\s*(\d{1,2}(?:\s*(?:,|&|and)\s*\d{1,2})*)\b", question, re.I):
        for raw in re.findall(r"\d+", group[1]):
            if not 1 <= int(raw) <= 12:
                raise ValueError("Choose a class from 1 to 12, Nursery or KG.")
            if int(raw) not in found:
                found.append(int(raw))
    return found


def _grade_label(grade: int) -> str:
    if grade == -2:
        return "Nursery"
    if grade == -1:
        return "Kindergarten"
    return f"Class {grade}"


def _match_school(question: str, schools: list[dict[str, Any]]) -> dict[str, Any] | None:
    q = question.casefold()
    from .family_setup import labels,mentions,norm
    from .public_sites import directory
    campuses=[s for s in schools if s["id"] in directory()]
    matches=[s for s in campuses if any(mentions(question,q) for q in labels(s))]
    if len(matches)==1:
        return matches[0]
    if campuses and (matches or re.search(r"\b(?:dps|delhi public school|modern school)\b",norm(question))):
        raise ValueError("Please specify one supported campus, including its branch or location.")
    schools=[s for s in schools if s not in campuses]
    exact, partial = [], []
    ignored = {"school", "model", "delhi", "synthetic", "demo", "only", "public",
               "senior", "secondary", "international", "high", "class", "example"}
    def mentioned(term):
        return bool(term and re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", q))
    for school in schools:
        name, sid = school["name"].casefold(), school["id"].casefold()
        if mentioned(name) or mentioned(sid):
            exact.append(school)
        elif "synthetic" not in name and any(mentioned(t) for t in re.split(r"[^a-z0-9]+", name+" "+sid)
                                             if len(t) >= 4 and t not in ignored):
            partial.append(school)
    matches = exact or partial
    if len(matches) > 1:
        raise ValueError("Multiple schools match. Please use the full school name.")
    return matches[0] if matches else None


def _clock_label(value: str | None) -> str:
    if not value or not re.fullmatch(r"\d{2}:\d{2}", value):
        return value or "Not announced"
    h, m = map(int, value.split(":"))
    suffix = "PM" if h >= 12 else "AM"
    hour12 = h % 12 or 12
    return f"{hour12}:{m:02d} {suffix}"


def _format_local_answer(question: str, decisions: list[dict[str, Any]], matched_labels: list[str], scenario: dict[str, Any] | None) -> str:
    """Clear, warm, strictly grounded parent summary when Bedrock is not configured or unavailable."""
    if not decisions:
        return (
            "I couldn't find a registered school to check yet. Add your child's school and class below, "
            "or choose Replay for historical examples."
        )

    lines: list[str] = []
    if scenario:
        lines.append(f"Historical replay ({scenario['title']} · {scenario['date']}):")

    attendance_plain = {
        "physical": "At school (in-person)",
        "remote": "Online / remote classes",
        "closed": "No classes for this activity",
        "unknown": "Not confirmed yet",
    }

    for idx, d in enumerate(decisions):
        label = matched_labels[idx] if idx < len(matched_labels) else f"{d['school_name']} ({_grade_label(d['grade'])})"
        att = attendance_plain.get(d["attendance"], "Not confirmed")
        timing = ""
        if d.get("start_time"):
            timing = f" Start time: {_clock_label(d['start_time'])}."
        elif d.get("earliest_start"):
            timing = f" Earliest permitted start: not before {_clock_label(d['earliest_start'])} (confirm exact reporting time with the school)."
        if d.get("latest_end"):
            timing += f" Must end by {_clock_label(d['latest_end'])}."

        if d["status"] == "confirmed":
            lines.append(f"• {label}: {d['headline']} — {att}.{timing}")
        elif d["status"] == "conflict":
            lines.append(f"• {label}: Conflicting notices — {d['headline']}. Please confirm directly with the school before leaving.{timing}")
        elif d["status"] == "stale":
            lines.append(f"• {label}: Source check is overdue — {d['headline']}. Do not rely on an old check; confirm with the school.")
        elif d["status"] == "needs_confirmation":
            lines.append(f"• {label}: School confirmation needed — {d['headline']}.{timing}")
        else:
            lines.append(f"• {label}: No verified instruction yet — absence of a notice never means school is open. Please check directly with the school.")

        if d.get("evidence"):
            quote = d["evidence"][0].get("quote", "").strip()
            if quote:
                lines.append(f'  Quoted notice: "{quote}"')

    if len(decisions) == 1 and decisions[0].get("summary"):
        lines.append("")
        lines.append(decisions[0]["summary"])

    return "\n".join(lines)


PARENT_SYSTEM_PROMPT = (
    "Select a plain explanation for each decision in input order. Return only a JSON "
    "array of strings, copying exactly one allowed phrase per row. No added instructions."
)


def explanation_choices(d):
    if d["status"] != "confirmed":
        return ["Confirm with the school before leaving.", "Please contact the school to confirm."]
    return {
        "remote": ["Classes are online.", "Join remotely."],
        "physical": ["Attend in person.", "Attendance is at school."],
        "closed": ["No class for this activity.", "This activity is suspended."],
    }.get(d["attendance"], ["Confirm attendance with the school."])


def validated_phrases(raw, rows):
    phrases = json.loads(raw)
    if not isinstance(phrases, list) or len(phrases) != len(rows) or any(
        phrase not in explanation_choices(row) for phrase, row in zip(phrases, rows)
    ):
        raise ValueError("Unverified explanation")
    return phrases


def answer_parent_question(service: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Resolve deterministic school decisions for a parent's question and synthesize a clear answer."""
    from .fixtures import get_scenarios

    question = (payload.get("question") or "").strip()
    if not question:
        raise ValueError("Please type a question to ask Kal Subah.")

    profiles = payload.get("profiles") or []
    explicit_mode = payload.get("mode")
    explicit_scenario_id = payload.get("scenario_id")
    default_date = payload.get("date")
    default_activity = payload.get("activity") or "regular"

    schools = service.store.list("SCHOOL")
    scenarios = get_scenarios()
    scenarios_by_id = {s["id"]: s for s in scenarios}

    parsed_grades = _parse_grades(question)
    parsed_date = None if explicit_mode == "replay" else _parse_date(question, default_date)
    parsed_activity = "exam" if _EXAM_RE.search(question) else default_activity
    if not _EXAM_RE.search(question) and re.search(r"\b(?:regular classes|class timetable|school day|have school|has school|holidays?|vacation)\b",question,re.I):
        parsed_activity="regular"
    matched_school = None if explicit_mode == "replay" else _match_school(question, schools)

    if len(parsed_grades) > 4:
        raise ValueError("Check at most four classes per question.")
    mode = explicit_mode or "live"
    scenario = None
    if mode == "replay":
        scenario = scenarios_by_id.get(explicit_scenario_id)
        if not scenario:
            raise ValueError("Select a historical scenario in Replay.")
    elif explicit_scenario_id:
        raise ValueError("Historical scenarios require Replay mode.")

    decision_requests: list[dict[str, Any]] = []
    matched_labels: list[str] = []
    timetables=[]

    if mode == "replay" and scenario:
        grades_to_check = parsed_grades or [scenario["grade"]]
        # For the "two children" scenario, compare Class 3 and Class 9 when user didn't specify a single grade
        if scenario["id"] == "delhi-primary-online" and not parsed_grades:
            grades_to_check = [3, 9]
        for g in grades_to_check[:4]:
            decision_requests.append(
                {
                    "school_id": scenario["school_id"],
                    "grade": g,
                    "date": scenario["date"],
                    "activity": "exam" if _EXAM_RE.search(question) else scenario["activity"],
                    "mode": "replay",
                    "scenario_id": scenario["id"],
                }
            )
            matched_labels.append(f"{_grade_label(g)} · {scenario['title']}")
    else:
        # Live mode: check matching saved profiles first
        q_lower = question.lower()
        named_profiles = [p for p in profiles if p.get("alias") and re.search(r"(?<!\w)" + re.escape(p["alias"].lower()) + r"(?!\w)", q_lower)]
        if any((parsed_grades and p["grade"] not in parsed_grades) or
               (matched_school and p["school_id"] != matched_school["id"]) for p in named_profiles):
            raise ValueError("The school or class differs from the saved profile. Check the child details.")
        target_profiles = named_profiles or (
            [p for p in profiles if p.get("grade") in parsed_grades] if parsed_grades else list(profiles)
        )

        if matched_school:
            target_profiles = [p for p in target_profiles if p["school_id"] == matched_school["id"]]
        if parsed_grades and target_profiles and not set(parsed_grades).issubset({p["grade"] for p in target_profiles}):
            if not matched_school or named_profiles:
                raise ValueError("Some requested classes have no matching profile. Specify the school and classes.")
            target_profiles = []
        if target_profiles:
            for p in target_profiles[:6]:
                timetables.append(p.get("timetable"))
                decision_requests.append(
                    {
                        "school_id": p["school_id"],
                        "grade": int(p["grade"]),
                        "date": parsed_date,
                        "activity": parsed_activity,
                        "mode": "live",
                    }
                )
                matched_labels.append(f"{p.get('alias', 'Child')} ({_grade_label(int(p['grade']))})")
        elif matched_school and parsed_grades:
            chosen_school = matched_school
            grades_to_check = parsed_grades
            for g in grades_to_check[:4]:
                decision_requests.append(
                    {
                        "school_id": chosen_school["id"],
                        "grade": g,
                        "date": parsed_date,
                        "activity": parsed_activity,
                        "mode": "live",
                    }
                )
                matched_labels.append(f"{chosen_school['name']} ({_grade_label(g)})")

    from .grounded import QuestionView, packet, scope, synthesize, failure_reason
    from .parent_answers import topic_for
    network=getattr(service,"network",None)
    feed=getattr(service,"preview_feed",None)
    public=getattr(service,"judge_demo",False)
    if mode=="live" and decision_requests:
        if network and hasattr(network,"prepare"):
            network.prepare(decision_requests)
        if network:
            for req in decision_requests:
                if req["school_id"]=="mams-delhi" or req["school_id"] in network.sites:
                    network.watch(req["school_id"],req["grade"])
        service=QuestionView(service)
        if topic_for(question)=="exam":
            parsed_activity="exam"
            for req in decision_requests:
                req["activity"]="exam"
    decisions: list[dict[str, Any]] = []
    for req in decision_requests:
        try:
            decisions.append(service.decide(req))
        except Exception as exc:
            raise ValueError("Could not verify the full family. Check school and class details.") from exc

    if mode=="live" and decisions and (network or any(timetables)):
        from .schedules import answer as from_plans, snapshot
        topic=topic_for(question)
        if topic in ("attendance","exam","timing","holidays","hours"):
            pairs=scope(decisions,service,question) if topic in ("attendance","exam","timing") else list(enumerate(decisions))
            checked=[d for i,d in pairs]
            if public:
                from .winter import release
                checked=[release(d) for d in checked]
            names=[matched_labels[i]+((" / Exam" if d["activity"]=="exam" else " / Regular classes") if len(pairs)>len(decisions) else "") for i,d in pairs]
            tables=[timetables[i] if timetables else None for i,d in pairs]
            infos=[snapshot(network,d["school_id"],d["grade"]) for d in checked]
            def next_check(d,day):
                row=service.decide(dict(mode="live",school_id=d["school_id"],grade=d["grade"],date=day,activity="regular"))
                return release(row) if public else row
            planned=from_plans(question,checked,names,tables,infos,topic,_ist_today(),next_check)
            if planned:
                if service.changed(decisions):
                    raise ValueError("The source changed during this check. Please ask again.")
                return planned
    if network and mode=="live" and decisions:
        from .campus_network import answer
        result=answer(network,question,decisions,matched_labels,parsed_date,topic_for(question))
        if result:
            return result
    if feed and mode=="live" and decisions and all(d["school_id"]=="mams-delhi" for d in decisions):
        from .class_review import answer_from_review
        checked=answer_from_review(feed,question,decisions,matched_labels,parsed_date,_ist_today(),topic_for(question))
        if checked:
            if service.changed(decisions):
                raise ValueError("School information changed while answering. Please check again.")
            return checked
    if mode=="live" and decisions and topic_for(question) in ("attendance","exam","timing"):
        pairs=scope(decisions,service,question)
        if len(pairs)>len(decisions):
            matched_labels=[matched_labels[i]+(" / Exam" if d["activity"]=="exam" else " / Regular classes") for i,d in pairs]
            decisions=[d for i,d in pairs]
    model_id = effective_model_id(service.config)
    engine = "local_fallback"
    ai_error: str | None = None
    ai_fallback = False
    usage: dict[str, Any] = {}

    from .parent_answers import respond
    info = respond(service, question, decisions, matched_labels, _ist_today()) if mode=="live" else None
    if info:
        answer = info["answer"]
        engine = "local_reference"
    elif mode=="live" and decisions and all(d["status"]=="unknown" for d in decisions):
        day = date.fromisoformat(parsed_date)
        answer = (f"{day:%A, %d %B %Y}\n" + ", ".join(matched_labels)
                  + " - I can't confirm attendance. No verified instruction covers this check.")
        if day.weekday()==6:
            answer += " Sunday alone does not confirm a holiday."
        answer += " Check with the school before travelling."
    elif mode=="replay" and model_id and decisions:
        user_payload = json.dumps([{"status": d["status"], "attendance": d["attendance"],
                                    "allowed": explanation_choices(d)} for d in decisions])
        try:
            answer, usage = converse_bedrock(
                PARENT_SYSTEM_PROMPT,
                user_payload,
                service.config,
                max_tokens=512,
                read_timeout=45,
            )
            phrases = validated_phrases(answer, decisions)
            answer = _format_local_answer(question, decisions, matched_labels, scenario)
            answer += "\n" + "\n".join(f"{label}: {phrase}" for label, phrase in zip(matched_labels, phrases))
            engine = "amazon_bedrock"
        except Exception as exc:
            logger.warning("bedrock_ask_failed type=%s", type(exc).__name__)
            ai_fallback = True
            ai_error = scrub_sensitive(str(exc))
            answer = _format_local_answer(question, decisions, matched_labels, scenario)
    else:
        answer = _format_local_answer(question, decisions, matched_labels, scenario)

    follow_ups = [] if scenario else ["What about exams tomorrow?", "Check my saved family for tomorrow"]

    is_local = service.config.auth_mode == "local"
    result: dict[str, Any] = {
        "answer": answer,
        "engine": engine,
        "bedrock_configured": bool(model_id),
        "ai_fallback": ai_fallback,
        "mode": mode,
        "scenario_id": scenario["id"] if scenario else None,
        "date": scenario["date"] if scenario else parsed_date,
        "activity": parsed_activity,
        "decisions": decisions,
        "labels": matched_labels,
        "follow_ups": follow_ups,
    }
    if mode=="live" and decisions:
        result["checks"]=[dict(label=label,activity=d["activity"],date=d["date"],
                               headline=d["headline"],status=d["status"],start=d["start_time"])
                          for label,d in zip(matched_labels,decisions)]
        result["topic"]=info["topic"] if info else "attendance"
        if len(decisions)>len(decision_requests):
            result["caption"]="Regular classes and exams / "+parsed_date
        directory=(feed and result["topic"]=="announcements" and
                   all(d["school_id"]=="mams-delhi" for d in decisions))
        if directory:
            result["directory"]=feed.snapshot()["mams-circulars"]
        # Empty reviewed index. Give an exact lookup without model inference.
        if directory and not any(info["_facts"].values()):
            index=result["directory"]
            result["answer"]="I found no reviewed class circulars for " + " and ".join(matched_labels) + " in this period."
            if index["items"]:
                first=index["items"][0]
                if first.get("subject"):
                    result["answer"]+=f" Circular {first['number']} is about a parent-teacher meeting for Class {first['grade']}."
                    if first["grade"] not in {d["grade"] for d in decisions}:
                        result["answer"]+=" That meeting is for a different class."
            elif index["state"] in ("checking","waiting"):
                result["answer"]+=" The school scan is still running. The MAMS panel updates automatically."
            elif index["state"] in ("partial","failed"):
                result["answer"]+=" The school scan is incomplete. Check the official listing below."
            result.update(engine="public_index",verification="index_only",related=[],proof=[])
        else:
            try:
                context,citations,pending=packet(service,payload,decisions,info,_ist_today())
                result["proof"]=[f for f in citations.values() if f["kind"] in ("notice","hours","search_result")]
                result["related"]=[] if directory else pending
                if model_id:
                    reply=synthesize(service,context,citations,pending,matched_labels,converse_bedrock)
                    usage=reply["usage"]
                    result.update(answer=reply["answer"],engine="amazon_bedrock",proof=reply["proof"],
                                  related=[] if directory else reply["related"],verification="passed")
            except Exception as exc:
                logger.warning("parent_evidence_check_failed type=%s",type(exc).__name__)
                if model_id:
                    ai_error=failure_reason(exc,local=is_local)
                    result["fallback_reason"]=ai_error
                    result.update(ai_fallback=True,verification="fallback")
        if service.changed(decisions):
            raise ValueError("School information changed while answering. Please check again.")
        result["related"]=[dict(name=x["name"],url=x["url"]) for x in result.get("related",[])]
        if result["topic"] in ("attendance","exam","timing") and any(d["status"]=="conflict" for d in decisions):
            result["warning"]="The notices disagree. Confirm with the school before making travel plans."
        elif any(d["status"]!="confirmed" for d in decisions) and result.get("topic","attendance") in ("attendance","exam","timing"):
            result["warning"]="Attendance is unconfirmed for at least one check. Contact the school before leaving."
    if info:
        calendar=info.pop("_calendar",None)
        if calendar:
            result["answer"]=calendar+"\n\n"+result["answer"]
        info.pop("_facts",None)
        info.pop("answer",None)
        result.update(info)
        if info["topic"] not in ("exam","timing"):
            result["decisions"] = []
        elif len(decisions)>len(decision_requests):
            result["caption"]="Regular classes and exams / "+parsed_date
        else:
            result["caption"] += " / " + parsed_date
        result["follow_ups"] = ["Do both children have school tomorrow?", "Show me the official sources."]
    if is_local:
        result["model_id"] = model_id or None
        result["auth_mode"] = bedrock_auth_mode(service.config)
        result["ai_error"] = ai_error
        result["usage"] = usage or None
    return result
