import json
import os
import random
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import requests

from database.db_init import is_serverless_env

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "will",
    "have", "has", "had", "not", "but", "can", "into", "their", "they", "them", "these",
    "those", "which", "what", "when", "where", "how", "why", "who", "also", "such",
    "more", "most", "some", "each", "only", "used", "using", "use", "one", "two", "three",
    "about", "between", "through", "over", "under", "after", "before", "while", "during",
    "than", "then", "there", "here", "been", "being", "its", "it's", "you", "your",
    "our", "any", "all", "very", "may", "might", "could", "should", "would", "because",
    "page", "unit", "module", "chapter", "notes", "introduction", "overview", "example",
}


def _resolve_provider_config() -> Dict[str, Any]:
    """Determine active AI provider configuration from environment variables."""
    provider = (os.getenv("AI_PROVIDER") or "auto").strip().lower()
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    custom_key = (os.getenv("AI_API_KEY") or "").strip()
    custom_base = (os.getenv("AI_BASE_URL") or "").strip().rstrip("/")

    if provider == "demo":
        return {"mode": "demo", "provider": "demo", "label": "DEMO MODE"}

    if provider in ("gemini", "auto") and gemini_key:
        return {
            "mode": "ai",
            "provider": "gemini",
            "api_key": gemini_key,
            "model": (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip(),
            "label": "LIVE AI (Gemini)",
        }

    if provider in ("openai", "auto") and openai_key:
        return {
            "mode": "ai",
            "provider": "openai",
            "api_key": openai_key,
            "base_url": "https://api.openai.com/v1",
            "model": (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip(),
            "label": "LIVE AI (OpenAI)",
        }

    if provider in ("custom", "groq", "auto") and custom_key:
        base_url = custom_base
        default_model = "llama-3.3-70b-versatile" if provider == "groq" else "gpt-4o-mini"
        if not base_url and provider == "groq":
            base_url = "https://api.groq.com/openai/v1"
        if base_url:
            return {
                "mode": "ai",
                "provider": provider if provider != "auto" else "custom",
                "api_key": custom_key,
                "base_url": base_url,
                "model": (os.getenv("AI_MODEL") or default_model).strip(),
                "label": f"LIVE AI ({provider.title() if provider != 'auto' else 'Custom'})",
            }

    return {"mode": "demo", "provider": "demo", "label": "DEMO MODE"}


def get_ai_status() -> Dict[str, Any]:
    """Return safe public AI configuration status (never exposes keys)."""
    cfg = _resolve_provider_config()
    return {
        "mode": cfg["mode"],
        "provider": cfg["provider"],
        "label": cfg["label"],
        "configured": cfg["mode"] == "ai",
        "model": cfg.get("model", "demo-heuristic"),
        "serverless": is_serverless_env(),
    }


def _extract_json_block(raw_text: str) -> Any:
    """Extract JSON object or array from model response text."""
    text = (raw_text or "").strip()
    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        obj_match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
        if obj_match:
            return json.loads(obj_match.group(1))
        raise


def _call_llm_json(system_prompt: str, user_prompt: str, timeout_sec: int = 35) -> Tuple[Optional[Any], str, Optional[str]]:
    """
    Call the configured AI API and expect JSON back.
    Returns (parsed_json_or_None, provider_label, error_notice_or_None).
    """
    cfg = _resolve_provider_config()
    if cfg["mode"] != "ai":
        return None, "DEMO MODE", "No AI API key configured in environment variables. Running in clearly labelled DEMO MODE."

    try:
        if cfg["provider"] == "gemini":
            model = cfg["model"]
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": cfg["api_key"],
            }
            payload = {
                "systemInstruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": 0.4,
                    "responseMimeType": "application/json",
                },
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise ValueError("Gemini API returned empty candidates.")
            parts = candidates[0].get("content", {}).get("parts") or []
            raw_content = "".join(p.get("text", "") for p in parts)
            parsed = _extract_json_block(raw_content)
            return parsed, cfg["label"], None

        # OpenAI / OpenAI-compatible
        url = f"{cfg['base_url']}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        }
        payload = {
            "model": cfg["model"],
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout_sec)
        resp.raise_for_status()
        data = resp.json()
        raw_content = data["choices"][0]["message"]["content"]
        parsed = _extract_json_block(raw_content)
        return parsed, cfg["label"], None

    except requests.Timeout:
        return None, "DEMO MODE (Fallback)", "Live AI request timed out. Showing clearly labelled DEMO MODE output."
    except requests.RequestException as exc:
        return None, "DEMO MODE (Fallback)", f"Live AI request failed ({exc.__class__.__name__}). Showing clearly labelled DEMO MODE output."
    except (ValueError, KeyError, json.JSONDecodeError):
        return None, "DEMO MODE (Fallback)", "Live AI returned an unexpected response format. Showing clearly labelled DEMO MODE output."


def _truncate_text(text: str, max_chars: int = 12000) -> str:
    cleaned = re.sub(r"\n?--- Page \d+ ---\n?", "\n", text or "").strip()
    return cleaned[:max_chars]


def _split_sentences(text: str) -> List[str]:
    cleaned = re.sub(r"\s+", " ", _truncate_text(text, 8000)).strip()
    raw = re.split(r"(?<=[.!?])\s+|\s*;\s*", cleaned)
    sentences = [s.strip() for s in raw if len(s.strip()) >= 20]
    if not sentences and cleaned:
        sentences = [line.strip() for line in text.splitlines() if len(line.strip()) >= 8]
    return sentences


def _extract_key_terms(text: str, limit: int = 8) -> List[str]:
    """Extract prominent concepts/terms from study text for Demo Mode heuristics."""
    # Look for capitalized phrases or frequent domain words
    phrases = re.findall(r"\b[A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2}\b", text or "")
    phrase_counts = Counter(p for p in phrases if p.lower() not in STOP_WORDS and len(p) > 2)

    words = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", (text or "").lower())
    word_counts = Counter(w for w in words if w not in STOP_WORDS)

    terms: List[str] = []
    seen_lower = set()
    for phrase, _ in phrase_counts.most_common(limit * 2):
        low = phrase.lower()
        if low not in seen_lower:
            seen_lower.add(low)
            terms.append(phrase)
        if len(terms) >= limit:
            break

    if len(terms) < limit:
        for word, _ in word_counts.most_common(limit * 2):
            if word not in seen_lower:
                seen_lower.add(word)
                terms.append(word.title())
            if len(terms) >= limit:
                break

    return terms or ["Core Concept", "System Architecture", "Key Principles"]


def _extract_topic_candidates(text: str) -> List[Tuple[str, str]]:
    """Parse unit headers and topic candidates from notes or syllabus text."""
    results: List[Tuple[str, str]] = []
    current_unit = "Unit 1"

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("--- Page"):
            continue

        unit_match = re.match(r"^(?:unit|module|chapter|part)\s*[-–:]?\s*([A-Za-z0-9]+)(?:\s*[:\-–]\s*(.*))?$", line, re.IGNORECASE)
        if unit_match:
            unit_num = unit_match.group(1)
            current_unit = f"Unit {unit_num}"
            trailing = (unit_match.group(2) or "").strip()
            if trailing:
                for item in re.split(r"[,;|]", trailing):
                    topic = item.strip(" .-•*\t")
                    if len(topic) >= 3:
                        results.append((current_unit, topic[:140]))
            continue

        # Bullet, numbered line, or comma-separated syllabus line
        cleaned = re.sub(r"^[\-\*\•\d\.\)\[\]xX\s]+", "", line).strip()
        if not cleaned:
            continue

        if "," in cleaned and len(cleaned) < 220:
            parts = [p.strip(" .") for p in cleaned.split(",") if len(p.strip(" .")) >= 3]
            if len(parts) >= 2:
                for part in parts:
                    results.append((current_unit, part[:140]))
                continue

        # Extract phrase before colon if definition line, or concise sentence stem
        if ":" in cleaned and len(cleaned.split(":", 1)[0]) <= 70:
            topic = cleaned.split(":", 1)[0].strip()
        else:
            words = cleaned.split()
            topic = " ".join(words[:9]).rstrip(".,;:")
        if len(topic) >= 3:
            results.append((current_unit, topic[:140]))

    # Deduplicate while preserving order
    seen = set()
    unique: List[Tuple[str, str]] = []
    for unit, topic in results:
        key = (unit.lower(), topic.lower())
        if key not in seen:
            seen.add(key)
            unique.append((unit, topic))
    return unique


def generate_study_notes(
    text: str,
    subject_name: str = "General",
    title: str = "",
) -> Dict[str, Any]:
    """Generate structured student-friendly summary notes (Live AI or DEMO MODE)."""
    source = _truncate_text(text)
    system_prompt = (
        "You are an expert educational tutor helping university students prepare for exams. "
        "Return ONLY valid JSON with keys: "
        '"title" (string), '
        '"summary_markdown" (string using ## headings, bullet points, bold key terms, and simple student-friendly explanations), '
        '"key_concepts" (array of 4 to 8 short concept strings).'
    )
    user_prompt = (
        f"Subject: {subject_name}\n"
        f"Requested Title: {title or 'Auto-generate a concise title'}\n\n"
        f"Study Material:\n{source}"
    )

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict) and ai_data.get("summary_markdown"):
        concepts = ai_data.get("key_concepts") or []
        if not isinstance(concepts, list):
            concepts = []
        return {
            "title": str(ai_data.get("title") or title or f"{subject_name} Study Notes")[:140],
            "summary_markdown": str(ai_data["summary_markdown"]).strip(),
            "key_concepts": [str(c).strip() for c in concepts if str(c).strip()][:10],
            "mode": "ai",
            "provider_label": provider_label,
            "notice": None,
        }

    # Clearly labelled DEMO MODE output grounded in the user's supplied notes
    terms = _extract_key_terms(source, limit=6)
    sentences = _split_sentences(source)
    resolved_title = title.strip() if title.strip() else f"{subject_name}: {terms[0]} Study Summary"

    bullet_points = sentences[:6] if sentences else [line.strip() for line in source.splitlines() if line.strip()][:6]
    if not bullet_points:
        bullet_points = [source[:220]]

    overview_line = bullet_points[0] if bullet_points else f"Core concepts covered under {subject_name}."
    concept_bullets = "\n".join(
        f"- **{term}**: Key concept identified in your {subject_name} material for focused revision."
        for term in terms
    )
    summary_bullets = "\n".join(f"- {pt}" for pt in bullet_points)
    exam_tips = (
        f"- Focus on clear definitions and real-world or code/diagram examples for **{terms[0]}**.\n"
        f"- Revise the relationship between **{terms[0]}** and **{terms[1] if len(terms) > 1 else 'related mechanisms'}** for short and long-answer questions.\n"
        "- Practice summarizing each bullet point in your own words without looking at the notes."
    )

    demo_markdown = (
        f"## Overview\n"
        f"{overview_line}\n\n"
        f"## Key Concepts Highlighted\n"
        f"{concept_bullets}\n\n"
        f"## Simplified Revision Points\n"
        f"{summary_bullets}\n\n"
        f"## Exam Preparation Tips\n"
        f"{exam_tips}"
    )

    return {
        "title": resolved_title[:140],
        "summary_markdown": demo_markdown,
        "key_concepts": terms,
        "mode": "demo",
        "provider_label": provider_label,
        "notice": notice or "Generated in clearly labelled DEMO MODE.",
    }


def generate_two_mark_questions(
    text: str,
    subject_name: str = "General",
    unit_name: str = "Unit 1",
    count: int = 6,
) -> Dict[str, Any]:
    """Generate B.Tech semester exam style 2-mark questions & answers."""
    count = max(2, min(int(count or 6), 12))
    source = _truncate_text(text)

    system_prompt = (
        "You are a B.Tech university exam preparation expert. "
        "Generate examination-oriented 2-mark short-answer questions and crisp, accurate answers (2-4 sentences each). "
        "Return ONLY valid JSON with key 'questions', an array of objects with keys: "
        '"unit_name" (string), "question" (string), "answer" (string).'
    )
    user_prompt = (
        f"Subject: {subject_name}\n"
        f"Default Unit: {unit_name}\n"
        f"Number of 2-mark questions: {count}\n\n"
        f"Source Notes / Syllabus Topics:\n{source}"
    )

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict) and isinstance(ai_data.get("questions"), list) and ai_data["questions"]:
        cleaned_qs = []
        for item in ai_data["questions"][:count]:
            if isinstance(item, dict) and item.get("question") and item.get("answer"):
                cleaned_qs.append(
                    {
                        "unit_name": str(item.get("unit_name") or unit_name).strip()[:60],
                        "question": str(item["question"]).strip(),
                        "answer": str(item["answer"]).strip(),
                    }
                )
        if cleaned_qs:
            return {
                "subject_name": subject_name,
                "unit_name": unit_name,
                "questions": cleaned_qs,
                "mode": "ai",
                "provider_label": provider_label,
                "notice": None,
            }

    # DEMO MODE: derive questions from parsed syllabus topics or sentences
    candidates = _extract_topic_candidates(source)
    sentences = _split_sentences(source)
    terms = _extract_key_terms(source, limit=count)

    # Map keywords to supporting sentences
    def find_supporting_sentence(keyword: str, fallback_idx: int) -> str:
        kw_low = keyword.lower()
        for sent in sentences:
            if kw_low in sent.lower():
                return sent
        if sentences:
            return sentences[fallback_idx % len(sentences)]
        return f"{keyword} is an essential concept in {subject_name} that helps structure problem solving and system behavior."

    demo_questions: List[Dict[str, str]] = []
    templates = [
        ("Define {topic} in the context of {subject}.", "{support} It forms a foundational building block in {subject} semester examinations."),
        ("What is the main purpose of {topic}?", "{support} Understanding its usage improves clarity, modularity, and correctness."),
        ("List two key characteristics or advantages of {topic}.", "1) {support} 2) It simplifies design and maintenance in {subject}."),
        ("Explain {topic} briefly with its significance.", "{support} In exams, highlight its definition followed by a concise application point."),
        ("State the difference or role of {topic} in {unit}.", "{support} It directly supports core operations covered under {unit}."),
        ("Write a short note on {topic}.", "{support} Remember to include key terminology when writing a 2-mark answer."),
    ]

    if candidates:
        for idx, (parsed_unit, topic) in enumerate(candidates[:count]):
            q_tpl, a_tpl = templates[idx % len(templates)]
            u_label = parsed_unit if re.search(r"(?:unit|module|chapter)\s*\d+", source, re.IGNORECASE) else unit_name
            support = find_supporting_sentence(topic.split()[0], idx)
            demo_questions.append(
                {
                    "unit_name": u_label,
                    "question": q_tpl.format(topic=topic, subject=subject_name, unit=u_label),
                    "answer": a_tpl.format(topic=topic, subject=subject_name, unit=u_label, support=support),
                }
            )
    else:
        for idx, term in enumerate(terms[:count]):
            q_tpl, a_tpl = templates[idx % len(templates)]
            support = find_supporting_sentence(term, idx)
            demo_questions.append(
                {
                    "unit_name": unit_name,
                    "question": q_tpl.format(topic=term, subject=subject_name, unit=unit_name),
                    "answer": a_tpl.format(topic=term, subject=subject_name, unit=unit_name, support=support),
                }
            )

    while len(demo_questions) < min(count, 4):
        idx = len(demo_questions)
        term = terms[idx % len(terms)]
        demo_questions.append(
            {
                "unit_name": unit_name,
                "question": f"Summarize the role of {term} in {subject_name}.",
                "answer": find_supporting_sentence(term, idx),
            }
        )

    return {
        "subject_name": subject_name,
        "unit_name": unit_name,
        "questions": demo_questions[:count],
        "mode": "demo",
        "provider_label": provider_label,
        "notice": notice or "Generated in clearly labelled DEMO MODE.",
    }


def _shuffle_mcqs(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Randomize both question order and option order for every MCQ."""
    shuffled_questions = []
    for item in questions:
        options = [str(opt).strip() for opt in item.get("options", []) if str(opt).strip()]
        correct = str(item.get("correct_answer", "")).strip()
        if correct and correct not in options:
            options = [correct] + options[:3]
        # Ensure exactly 4 unique options
        deduped = []
        for opt in options:
            if opt not in deduped:
                deduped.append(opt)
        while len(deduped) < 4:
            deduped.append(f"Alternative option {len(deduped) + 1}")
        deduped = deduped[:4]
        if correct not in deduped:
            deduped[0] = correct
        random.shuffle(deduped)

        shuffled_questions.append(
            {
                "question": str(item["question"]).strip(),
                "options": deduped,
                "correct_answer": correct,
                "explanation": str(item.get("explanation") or "").strip(),
            }
        )
    random.shuffle(shuffled_questions)
    return shuffled_questions


def generate_mcqs(
    text: str,
    subject_name: str = "General",
    count: int = 5,
) -> Dict[str, Any]:
    """Generate randomized 4-option MCQs from study material."""
    count = max(3, min(int(count or 5), 15))
    source = _truncate_text(text)

    system_prompt = (
        "You are an academic assessment generator. Create clear 4-option multiple-choice questions strictly based on the material. "
        "Return ONLY valid JSON with key 'questions', an array of objects with keys: "
        '"question" (string), "options" (array of exactly 4 distinct strings), '
        '"correct_answer" (exact matching string from options), "explanation" (concise explanation string).'
    )
    user_prompt = (
        f"Subject: {subject_name}\n"
        f"Question Count: {count}\n\n"
        f"Study Material:\n{source}"
    )

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict) and isinstance(ai_data.get("questions"), list) and ai_data["questions"]:
        valid = []
        for item in ai_data["questions"][:count]:
            if (
                isinstance(item, dict)
                and item.get("question")
                and isinstance(item.get("options"), list)
                and len(item["options"]) >= 4
                and item.get("correct_answer")
            ):
                valid.append(item)
        if valid:
            return {
                "subject_name": subject_name,
                "questions": _shuffle_mcqs(valid),
                "mode": "ai",
                "provider_label": provider_label,
                "notice": None,
            }

    # DEMO MODE: build factual MCQs from extracted sentences & concepts
    terms = _extract_key_terms(source, limit=max(count + 3, 6))
    sentences = _split_sentences(source)
    candidates = _extract_topic_candidates(source)

    demo_items: List[Dict[str, Any]] = []
    for idx in range(count):
        term = terms[idx % len(terms)]
        distractors = [t for t in terms if t != term]
        while len(distractors) < 3:
            distractors.append(f"Unrelated Concept {len(distractors) + 1}")
        chosen_distractors = distractors[:3]

        matching_sent = next((s for s in sentences if term.lower() in s.lower()), None)
        if matching_sent and len(matching_sent) <= 190:
            # Blank out the key term in the sentence for a realistic MCQ
            pattern = re.compile(re.escape(term), re.IGNORECASE)
            if pattern.search(matching_sent):
                blanked = pattern.sub("______", matching_sent, count=1)
                q_text = f"Fill in the blank based on your {subject_name} notes: \"{blanked}\""
                correct = term
                explanation = f"According to the notes: \"{matching_sent}\""
                opts = [correct] + chosen_distractors
                demo_items.append(
                    {
                        "question": q_text,
                        "options": opts,
                        "correct_answer": correct,
                        "explanation": explanation,
                    }
                )
                continue

        topic_label = candidates[idx][1] if idx < len(candidates) else term
        q_text = f"Which concept from {subject_name} is directly associated with '{topic_label}' in the provided study material?"
        correct = topic_label
        filtered_distractors = [d for d in chosen_distractors if d.lower() != correct.lower()]
        while len(filtered_distractors) < 3:
            filtered_distractors.append(f"Unrelated Concept {len(filtered_distractors) + 1}")
        opts = [correct] + filtered_distractors[:3]
        explanation = matching_sent or f"'{topic_label}' is explicitly covered in your uploaded/pasted {subject_name} material."
        demo_items.append(
            {
                "question": q_text,
                "options": opts,
                "correct_answer": correct,
                "explanation": explanation,
            }
        )

    return {
        "subject_name": subject_name,
        "questions": _shuffle_mcqs(demo_items),
        "mode": "demo",
        "provider_label": provider_label,
        "notice": notice or "Generated in clearly labelled DEMO MODE.",
    }


def generate_revision_checklist(text: str, subject_name: str = "General") -> Dict[str, Any]:
    """Generate a subject-wise and unit-wise quick revision checklist."""
    source = _truncate_text(text)

    system_prompt = (
        "You extract concise, actionable study revision checklist topics from notes or syllabus outlines. "
        "Organize topics unit-wise when unit/module/chapter headings are present. "
        "Return ONLY valid JSON with key 'items', an array of objects with keys: "
        '"unit_name" (string, e.g. "Unit 1"), "topic_title" (short topic string).'
    )
    user_prompt = f"Subject: {subject_name}\n\nNotes or Syllabus:\n{source}"

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict) and isinstance(ai_data.get("items"), list) and ai_data["items"]:
        parsed_items = []
        for item in ai_data["items"][:30]:
            if isinstance(item, dict) and item.get("topic_title"):
                parsed_items.append(
                    {
                        "unit_name": str(item.get("unit_name") or "General Topics").strip()[:60],
                        "topic_title": str(item["topic_title"]).strip()[:150],
                    }
                )
        if parsed_items:
            return {
                "subject_name": subject_name,
                "items": parsed_items,
                "mode": "ai",
                "provider_label": provider_label,
                "notice": None,
            }

    # DEMO MODE: accurate parser for unit-wise syllabus & lecture notes
    candidates = _extract_topic_candidates(source)
    if not candidates:
        terms = _extract_key_terms(source, limit=6)
        candidates = [("Unit 1", term) for term in terms]

    items = [{"unit_name": u, "topic_title": t} for u, t in candidates[:25]]
    return {
        "subject_name": subject_name,
        "items": items,
        "mode": "demo",
        "provider_label": provider_label,
        "notice": notice or "Generated in clearly labelled DEMO MODE.",
    }


def analyse_exam_answer(
    question_text: str,
    student_answer: str,
    max_marks: int = 10,
    reference_notes: str = "",
) -> Dict[str, Any]:
    """Evaluate a student's exam answer and return structured feedback + indicative marks."""
    max_marks = int(max_marks) if int(max_marks) in (2, 5, 10, 16) else 10
    disclaimer = (
        "Important Disclaimer: AI-assigned marks are purely indicative for practice and self-evaluation, "
        "and are NOT official university or examination marks."
    )

    system_prompt = (
        "You are an academic exam evaluator. Evaluate the student's answer fairly on: "
        "(1) Answer relevance, (2) Concept correctness, (3) Missing important points, "
        "(4) Grammar and clarity, (5) Explanation quality. "
        "Return ONLY valid JSON with keys: "
        '"indicative_marks" (number between 0 and max_marks), '
        '"criteria_scores" (object with keys "relevance", "concept_correctness", "completeness", "grammar_clarity", "explanation_quality", each 0-100 integer), '
        '"strengths" (array of strings), '
        '"missing_concepts" (array of strings), '
        '"suggested_improvements" (array of strings), '
        '"improved_sample_answer" (string).'
    )
    user_prompt = (
        f"Maximum Marks Scheme: {max_marks}\n"
        f"Exam Question: {question_text}\n"
        f"Reference Notes (if provided): {_truncate_text(reference_notes, 4000) or 'None provided'}\n\n"
        f"Student Answer:\n{student_answer}"
    )

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict) and "indicative_marks" in ai_data and ai_data.get("improved_sample_answer"):
        try:
            raw_marks = float(ai_data["indicative_marks"])
        except (TypeError, ValueError):
            raw_marks = round(max_marks * 0.6, 1)
        bounded_marks = round(max(0.0, min(raw_marks, float(max_marks))), 1)
        criteria = ai_data.get("criteria_scores") or {}
        return {
            "indicative_marks": bounded_marks,
            "max_marks": max_marks,
            "criteria_scores": {
                "relevance": int(criteria.get("relevance", 70)),
                "concept_correctness": int(criteria.get("concept_correctness", 70)),
                "completeness": int(criteria.get("completeness", 65)),
                "grammar_clarity": int(criteria.get("grammar_clarity", 75)),
                "explanation_quality": int(criteria.get("explanation_quality", 70)),
            },
            "strengths": [str(s) for s in (ai_data.get("strengths") or [])][:6],
            "missing_concepts": [str(m) for m in (ai_data.get("missing_concepts") or [])][:6],
            "suggested_improvements": [str(i) for i in (ai_data.get("suggested_improvements") or [])][:6],
            "improved_sample_answer": str(ai_data["improved_sample_answer"]).strip(),
            "disclaimer": disclaimer,
            "mode": "ai",
            "provider_label": provider_label,
            "notice": None,
        }

    # DEMO MODE: transparent rubric-based heuristic analysis
    ans_words = re.findall(r"\b[A-Za-z0-9']+\b", student_answer or "")
    q_terms = set(_extract_key_terms(question_text + "\n" + reference_notes, limit=8))
    q_words = {w.lower() for w in re.findall(r"\b[A-Za-z]{4,}\b", question_text + " " + reference_notes) if w.lower() not in STOP_WORDS}
    ans_word_set = {w.lower() for w in ans_words}

    overlap = len(q_words & ans_word_set)
    relevance_score = min(95, 45 + overlap * 12) if q_words else 70

    expected_words = {2: 35, 5: 90, 10: 170, 16: 250}.get(max_marks, 120)
    depth_ratio = min(1.0, len(ans_words) / max(expected_words, 1))
    completeness_score = int(round(30 + depth_ratio * 60))

    sentences = [s.strip() for s in re.split(r"[.!?]+", student_answer or "") if s.strip()]
    starts_upper = sum(1 for s in sentences if s[0].isupper())
    grammar_score = 55
    if sentences:
        grammar_score = min(92, 60 + int((starts_upper / len(sentences)) * 25) + (10 if (student_answer or "").strip().endswith((".", "!", "?")) else 0))

    explanation_score = min(90, int(round((relevance_score * 0.4) + (completeness_score * 0.6))))
    concept_score = min(92, int(round((relevance_score * 0.65) + (completeness_score * 0.35))))

    overall_ratio = (relevance_score + concept_score + completeness_score + grammar_score + explanation_score) / 500.0
    indicative_marks = round(max(0.5 if len(ans_words) > 4 else 0.0, overall_ratio * max_marks), 1)

    strengths = []
    if relevance_score >= 65:
        strengths.append("Addresses the core terms asked in the question directly.")
    if len(sentences) >= 2:
        strengths.append("Structured across multiple readable sentences.")
    if grammar_score >= 75:
        strengths.append("Clear capitalization, punctuation, and understandable phrasing.")
    if not strengths:
        strengths.append("Provides a starting attempt at answering the prompt.")

    missing = []
    missing_terms = [t for t in q_terms if t.lower() not in (student_answer or "").lower()]
    if missing_terms:
        missing.append(f"Explicit discussion of key concepts: {', '.join(missing_terms[:4])}.")
    if len(ans_words) < expected_words * 0.7:
        missing.append(f"Supporting depth/examples expected for a {max_marks}-mark answer (~{expected_words} words target).")
    if "example" not in (student_answer or "").lower() and max_marks >= 5:
        missing.append("A concrete practical example, diagram explanation, or application scenario.")

    improvements = [
        "Open with a crisp 1-sentence formal definition of the core concept.",
        "Organize supporting points as numbered bullets or short subheadings.",
        f"Calibrate length and technical detail to match a {max_marks}-mark question.",
    ]

    key_list = ", ".join(list(q_terms)[:3]) or "the core principle"
    sample_answer = (
        f"Definition: {question_text.strip().rstrip('?')} involves {key_list}. "
        f"Key Points: 1) Clearly state its fundamental mechanism and purpose. "
        f"2) Explain how it operates with standard terminology and an illustrative example. "
        f"3) Summarize its practical benefit or exam-relevant edge cases."
    )

    return {
        "indicative_marks": indicative_marks,
        "max_marks": max_marks,
        "criteria_scores": {
            "relevance": relevance_score,
            "concept_correctness": concept_score,
            "completeness": completeness_score,
            "grammar_clarity": grammar_score,
            "explanation_quality": explanation_score,
        },
        "strengths": strengths,
        "missing_concepts": missing or ["No major conceptual gaps detected for this prompt length."],
        "suggested_improvements": improvements,
        "improved_sample_answer": sample_answer,
        "disclaimer": disclaimer,
        "mode": "demo",
        "provider_label": provider_label,
        "notice": notice or "Evaluated in clearly labelled DEMO MODE.",
    }
