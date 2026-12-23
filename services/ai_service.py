import json
import os
import random
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import requests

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


class InsufficientMaterialError(Exception):
    """Raised when the supplied study material lacks enough content to generate authentic output."""


class AIServiceError(Exception):
    """Raised when an external AI request fails or returns invalid data."""


def _resolve_provider_config() -> Dict[str, Any]:
    """Determine active AI provider configuration from environment variables."""
    provider = (os.getenv("AI_PROVIDER") or "auto").strip().lower()
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    custom_key = (os.getenv("AI_API_KEY") or "").strip()
    custom_base = (os.getenv("AI_BASE_URL") or "").strip().rstrip("/")

    if provider == "local":
        return {"mode": "local", "provider": "local", "label": "Local Study Engine"}

    if provider in ("gemini", "auto") and gemini_key:
        return {
            "mode": "ai",
            "provider": "gemini",
            "api_key": gemini_key,
            "model": (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip(),
            "label": "Cloud AI (Gemini)",
        }

    if provider in ("openai", "auto") and openai_key:
        return {
            "mode": "ai",
            "provider": "openai",
            "api_key": openai_key,
            "base_url": "https://api.openai.com/v1",
            "model": (os.getenv("OPENAI_MODEL") or "gpt-4o-mini").strip(),
            "label": "Cloud AI (OpenAI)",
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
                "label": f"Cloud AI ({provider.title() if provider != 'auto' else 'Custom'})",
            }

    return {"mode": "local", "provider": "local", "label": "Local Study Engine"}


def get_ai_status() -> Dict[str, Any]:
    """Return safe public AI configuration status (never exposes API keys)."""
    cfg = _resolve_provider_config()
    return {
        "mode": cfg["mode"],
        "provider": cfg["provider"],
        "label": cfg["label"],
        "configured": cfg["mode"] == "ai",
        "model": cfg.get("model", "extractive-study-engine"),
    }


def _extract_json_block(raw_text: str) -> Any:
    """Extract JSON object or array from model response text."""
    text = (raw_text or "").strip()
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
    Call the configured AI API and expect validated JSON back.
    Returns (parsed_json_or_None, provider_label, notice_or_None).
    """
    cfg = _resolve_provider_config()
    if cfg["mode"] != "ai":
        return None, "Local Study Engine", None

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
                    "temperature": 0.3,
                    "responseMimeType": "application/json",
                },
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout_sec)
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise ValueError("AI service returned empty candidates.")
            parts = candidates[0].get("content", {}).get("parts") or []
            raw_content = "".join(p.get("text", "") for p in parts)
            parsed = _extract_json_block(raw_content)
            return parsed, cfg["label"], None

        url = f"{cfg['base_url']}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        }
        payload = {
            "model": cfg["model"],
            "temperature": 0.3,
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
        return (
            None,
            "Local Study Engine",
            "Cloud AI request timed out. Output generated using local content analysis from your supplied notes.",
        )
    except requests.RequestException as exc:
        return (
            None,
            "Local Study Engine",
            f"Cloud AI service could not be reached ({exc.__class__.__name__}). Output generated using local content analysis from your supplied notes.",
        )
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return (
            None,
            "Local Study Engine",
            "Cloud AI returned an unexpected response format. Output generated using local content analysis from your supplied notes.",
        )


def _truncate_text(text: str, max_chars: int = 12000) -> str:
    cleaned = re.sub(r"\n?--- Page \d+ ---\n?", "\n", text or "").strip()
    return cleaned[:max_chars]


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _split_sentences(text: str) -> List[str]:
    """Extract clean, deduplicated informative sentences from supplied study material."""
    raw_lines = [line.strip() for line in _truncate_text(text, 10000).splitlines() if line.strip()]
    sentences: List[str] = []
    seen = set()

    for line in raw_lines:
        # Preserve unit headings separately or split line into sentences
        cleaned_line = re.sub(r"^[\-\*\•\d\.\)\s]+", "", line).strip()
        if not cleaned_line:
            continue
        parts = re.split(r"(?<=[.!?])\s+|\s*;\s*", cleaned_line)
        for part in parts:
            s = _normalize_whitespace(part)
            if len(s) < 18:
                continue
            key = s.lower().rstrip(".")
            if key not in seen:
                seen.add(key)
                sentences.append(s if s[-1] in ".!?" else f"{s}.")
    return sentences


def _extract_key_terms(text: str, limit: int = 10) -> List[str]:
    """Extract prominent technical terms and concepts actually present in the supplied text."""
    phrases = re.findall(r"\b[A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2}\b", text or "")
    phrase_counts = Counter(p for p in phrases if p.lower() not in STOP_WORDS and len(p) > 2)

    words = re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,}\b", (text or "").lower())
    word_counts = Counter(w for w in words if w not in STOP_WORDS)

    terms: List[str] = []
    seen_lower = set()
    for phrase, _ in phrase_counts.most_common(limit * 3):
        low = phrase.lower()
        if low not in seen_lower:
            seen_lower.add(low)
            terms.append(phrase)
        if len(terms) >= limit:
            break

    if len(terms) < limit:
        for word, _ in word_counts.most_common(limit * 3):
            if word not in seen_lower:
                seen_lower.add(word)
                terms.append(word.title())
            if len(terms) >= limit:
                break

    return terms


def _extract_topic_candidates(text: str) -> List[Tuple[str, str]]:
    """Parse unit headers and topic items from notes or syllabus outlines."""
    results: List[Tuple[str, str]] = []
    current_unit = "Unit 1"

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("--- Page"):
            continue

        unit_match = re.match(
            r"^(?:unit|module|chapter|part)\s*[-–:]?\s*([A-Za-z0-9]+)(?:\s*[:\-–]\s*(.*))?$",
            line,
            re.IGNORECASE,
        )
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

        cleaned = re.sub(r"^[\-\*\•\d\.\)\[\]xX\s]+", "", line).strip()
        if not cleaned:
            continue

        if "," in cleaned and len(cleaned) < 220:
            parts = [p.strip(" .") for p in cleaned.split(",") if len(p.strip(" .")) >= 3]
            if len(parts) >= 2:
                for part in parts:
                    results.append((current_unit, part[:140]))
                continue

        if ":" in cleaned and len(cleaned.split(":", 1)[0]) <= 70:
            topic = cleaned.split(":", 1)[0].strip()
        else:
            words = cleaned.split()
            topic = " ".join(words[:9]).rstrip(".,;:")
        if len(topic) >= 3:
            results.append((current_unit, topic[:140]))

    seen = set()
    unique: List[Tuple[str, str]] = []
    for unit, topic in results:
        key = (unit.lower(), topic.lower())
        if key not in seen:
            seen.add(key)
            unique.append((unit, topic))
    return unique


def _extract_definitions(sentences: List[str]) -> List[Tuple[str, str]]:
    """Identify factual 'Term is/refers to/means ...' definitions from source sentences."""
    defs: List[Tuple[str, str]] = []
    seen = set()
    pattern = re.compile(
        r"^([A-Za-z0-9][A-Za-z0-9 \-/()]{2,48}?)\s+(?:is defined as|refers to|means|is a|is an|are|represents)\s+(.+)$",
        re.IGNORECASE,
    )
    for sent in sentences:
        m = pattern.match(sent)
        if m:
            term = m.group(1).strip(" .:-")
            if term.lower() in STOP_WORDS or len(term.split()) > 6:
                continue
            key = term.lower()
            if key not in seen:
                seen.add(key)
                defs.append((term, sent))
    return defs


def _extract_formulas(text: str) -> List[str]:
    """Extract equations/formulas explicitly present in the supplied material."""
    formulas: List[str] = []
    seen = set()
    for line in _truncate_text(text, 8000).splitlines():
        s = line.strip()
        if not s or len(s) > 140:
            continue
        if re.search(r"[A-Za-z0-9\)]\s*=\s*[A-Za-z0-9\(\[]", s) or re.search(r"\bO\([^)]+\)", s):
            if s.lower() not in seen:
                seen.add(s.lower())
                formulas.append(s)
    return formulas[:6]


def _extract_examples(sentences: List[str]) -> List[str]:
    """Extract example sentences explicitly present in the supplied material."""
    examples: List[str] = []
    for sent in sentences:
        if re.search(r"\b(?:for example|e\.g\.|such as|for instance)\b", sent, re.IGNORECASE):
            examples.append(sent)
    return examples[:5]


def _ensure_sufficient_content(text: str, min_words: int = 10, require_sentences: bool = False) -> str:
    """Validate that source content has enough substance for authentic generation."""
    source = _truncate_text(text)
    words = re.findall(r"[A-Za-z0-9]+", source)
    if len(words) < min_words:
        raise InsufficientMaterialError(
            "The supplied study material is too short to generate accurate content without inventing details. "
            "Please upload a richer PDF or paste at least a few complete sentences or syllabus topics."
        )
    if require_sentences and len(_split_sentences(source)) < 2:
        raise InsufficientMaterialError(
            "Please provide at least two complete study sentences or explanatory points so accurate questions can be grounded in your material."
        )
    return source


def generate_study_notes(
    text: str,
    subject_name: str = "General",
    title: str = "",
) -> Dict[str, Any]:
    """Generate structured student-friendly summary notes strictly grounded in supplied text."""
    source = _ensure_sufficient_content(text, min_words=12)

    system_prompt = (
        "You are a precise academic tutor. Summarize ONLY the information supported by the supplied study material. "
        "Do NOT invent facts, numbers, or formulas not present in the source. Remove repetition and filler. "
        "Include main headings, important concepts, definitions, key points, and formulas/examples when present in the source. "
        "Return ONLY valid JSON with keys: "
        '"title" (string), '
        '"summary_markdown" (string using ## headings, bullet points, bold key terms, simple clear explanations), '
        '"key_concepts" (array of 3 to 8 short concept strings found in the source).'
    )
    user_prompt = (
        f"Subject: {subject_name}\n"
        f"Requested Title: {title or 'Auto-generate a concise title'}\n\n"
        f"Study Material:\n{source}"
    )

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict):
        md = str(ai_data.get("summary_markdown") or "").strip()
        if len(md) >= 40:
            concepts = [str(c).strip() for c in (ai_data.get("key_concepts") or []) if str(c).strip()]
            return {
                "title": str(ai_data.get("title") or title or f"{subject_name} Study Notes")[:140],
                "summary_markdown": md,
                "key_concepts": concepts[:10],
                "mode": "ai",
                "provider_label": provider_label,
                "notice": None,
            }
        if notice is None and provider_label.startswith("Cloud AI"):
            notice = "Cloud AI returned an incomplete summary. Output generated using local content analysis from your supplied notes."

    # Accurate extractive summary built strictly from supplied source
    sentences = _split_sentences(source)
    terms = _extract_key_terms(source, limit=8)
    defs = _extract_definitions(sentences)
    formulas = _extract_formulas(source)
    examples = _extract_examples(sentences)
    topics = _extract_topic_candidates(source)

    resolved_title = title.strip() if title.strip() else (
        f"{subject_name}: {terms[0]} Summary" if terms else f"{subject_name} Study Summary"
    )

    sections: List[str] = []

    if sentences:
        overview = " ".join(sentences[:2])
        sections.append(f"## Overview\n{overview}")
    elif topics:
        sections.append(f"## Overview\nTopics covered under **{subject_name}**: " + ", ".join(t for _, t in topics[:6]) + ".")

    if defs:
        def_lines = "\n".join(f"- **{term}**: {sent}" for term, sent in defs[:6])
        sections.append(f"## Key Concepts & Definitions\n{def_lines}")
    elif terms:
        # Pair each term with its supporting sentence from source
        concept_lines = []
        used_sents = set()
        for term in terms[:6]:
            match = next((s for s in sentences if term.lower() in s.lower() and s not in used_sents), None)
            if match:
                used_sents.add(match)
                concept_lines.append(f"- **{term}**: {match}")
            else:
                concept_lines.append(f"- **{term}**")
        if concept_lines:
            sections.append("## Important Concepts\n" + "\n".join(concept_lines))

    # Remaining non-duplicate key points
    def_sents = {s for _, s in defs}
    ex_set = set(examples)
    key_points = [s for s in sentences if s not in def_sents and s not in ex_set][:8]
    if not key_points and sentences:
        key_points = sentences[:6]
    if key_points:
        sections.append("## Key Points\n" + "\n".join(f"- {pt}" for pt in key_points))
    elif topics:
        sections.append("## Syllabus Topics\n" + "\n".join(f"- **{u}**: {t}" for u, t in topics[:10]))

    if formulas:
        sections.append("## Formulas & Expressions\n" + "\n".join(f"- `{f}`" for f in formulas))

    if examples:
        sections.append("## Examples from Material\n" + "\n".join(f"- {ex}" for ex in examples))

    summary_md = "\n\n".join(sections).strip()
    if not summary_md:
        raise InsufficientMaterialError(
            "Unable to extract structured summary points. Please supply clearer text or lecture notes."
        )

    return {
        "title": resolved_title[:140],
        "summary_markdown": summary_md,
        "key_concepts": terms[:8],
        "mode": "local",
        "provider_label": provider_label,
        "notice": notice,
    }


def generate_two_mark_questions(
    text: str,
    subject_name: str = "General",
    unit_name: str = "Unit 1",
    count: int = 6,
) -> Dict[str, Any]:
    """Generate concise 2-mark exam Q&A strictly grounded in the supplied notes/topics."""
    count = max(2, min(int(count or 6), 12))
    source = _ensure_sufficient_content(text, min_words=8)

    system_prompt = (
        "You are a university exam preparation tutor. Generate concise 2-mark short-answer questions and answers "
        "strictly based on the supplied notes or syllabus topics. Each answer must be technically accurate, concise "
        "(2 to 4 meaningful sentences), use simple language with important keywords, and contain zero unsupported claims or duplicates. "
        "Return ONLY valid JSON with key 'questions', an array of objects with keys: "
        '"unit_name" (string), "question" (string), "answer" (string).'
    )
    user_prompt = (
        f"Subject: {subject_name}\n"
        f"Default Unit: {unit_name}\n"
        f"Requested number of 2-mark questions (generate fewer if material only supports fewer unique questions): {count}\n\n"
        f"Source Material:\n{source}"
    )

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict) and isinstance(ai_data.get("questions"), list) and ai_data["questions"]:
        cleaned_qs = []
        seen_q = set()
        for item in ai_data["questions"][:count]:
            if isinstance(item, dict):
                q_txt = _normalize_whitespace(str(item.get("question") or ""))
                a_txt = _normalize_whitespace(str(item.get("answer") or ""))
                if len(q_txt) >= 10 and len(a_txt) >= 15 and q_txt.lower() not in seen_q:
                    seen_q.add(q_txt.lower())
                    cleaned_qs.append(
                        {
                            "unit_name": _normalize_whitespace(str(item.get("unit_name") or unit_name))[:60] or unit_name,
                            "question": q_txt,
                            "answer": a_txt,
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
        if notice is None and provider_label.startswith("Cloud AI"):
            notice = "Cloud AI returned unusable question output. Generated using local content analysis from your supplied notes."

    # Grounded local question-answer extraction (zero generic filler)
    sentences = _split_sentences(source)
    defs = _extract_definitions(sentences)
    candidates = _extract_topic_candidates(source)
    terms = _extract_key_terms(source, limit=max(count * 2, 8))
    has_explicit_units = bool(re.search(r"(?:unit|module|chapter)\s*\d+", source, re.IGNORECASE))

    if not sentences and not candidates:
        raise InsufficientMaterialError(
            "Insufficient study material to generate grounded 2-mark questions. Please add detailed lecture notes or syllabus topics."
        )

    def _collect_supporting_answer(keyword: str, exclude_sent: str = "") -> str:
        kw_low = keyword.lower()
        related = [s for s in sentences if kw_low in s.lower() and s != exclude_sent]
        if exclude_sent:
            related.insert(0, exclude_sent)
        if not related:
            return ""
        # Return 1-3 actual sentences (up to ~65 words) from source material
        chosen: List[str] = []
        word_total = 0
        for s in related:
            if s in chosen:
                continue
            chosen.append(s)
            word_total += len(s.split())
            if len(chosen) >= 3 or word_total >= 55:
                break
        return " ".join(chosen)

    questions_out: List[Dict[str, str]] = []
    seen_q_keys = set()
    seen_ans_keys = set()

    # 1. Prioritize real definitions found in the notes
    for term, def_sent in defs:
        if len(questions_out) >= count:
            break
        q_text = f"Define {term}."
        ans_text = _collect_supporting_answer(term, exclude_sent=def_sent)
        if q_text.lower() not in seen_q_keys and ans_text and ans_text.lower() not in seen_ans_keys:
            seen_q_keys.add(q_text.lower())
            seen_ans_keys.add(ans_text.lower())
            questions_out.append({"unit_name": unit_name, "question": q_text, "answer": ans_text})

    # 2. Build questions from extracted key terms matched against real source sentences
    q_patterns = [
        "Explain {term} in {subject}.",
        "What is the significance of {term}?",
        "Write a short note on {term}.",
        "How does {term} work in {subject}?",
    ]
    for idx, term in enumerate(terms):
        if len(questions_out) >= count:
            break
        if any(term.lower() in existing for existing in seen_q_keys):
            continue
        ans_text = _collect_supporting_answer(term)
        if not ans_text or ans_text.lower() in seen_ans_keys:
            continue
        q_text = q_patterns[idx % len(q_patterns)].format(term=term, subject=subject_name)
        seen_q_keys.add(q_text.lower())
        seen_ans_keys.add(ans_text.lower())
        questions_out.append({"unit_name": unit_name, "question": q_text, "answer": ans_text})

    # 3. Use unit/topic syllabus candidates matched against supporting sentences (never fabricate unsupported answers)
    for idx, (parsed_unit, topic) in enumerate(candidates):
        if len(questions_out) >= count:
            break
        u_label = parsed_unit if has_explicit_units else unit_name
        first_kw = next((w for w in re.findall(r"[A-Za-z0-9]+", topic) if w.lower() not in STOP_WORDS and len(w) > 2), topic)
        ans_text = _collect_supporting_answer(first_kw)
        if not ans_text or ans_text.lower() in seen_ans_keys:
            continue
        q_text = f"Explain {topic} briefly."
        if q_text.lower() in seen_q_keys:
            continue
        seen_q_keys.add(q_text.lower())
        seen_ans_keys.add(ans_text.lower())
        questions_out.append({"unit_name": u_label, "question": q_text, "answer": ans_text})

    # 4. Remaining unique factual sentences turned into direct exam prompts
    for idx, sent in enumerate(sentences):
        if len(questions_out) >= count:
            break
        if sent.lower() in seen_ans_keys:
            continue
        sent_terms = _extract_key_terms(sent, limit=2)
        focus = sent_terms[0] if sent_terms else f"Point {idx + 1}"
        q_text = f"State the key concept regarding {focus} in {subject_name}."
        if q_text.lower() in seen_q_keys:
            continue
        ans_text = sent
        if idx + 1 < len(sentences) and focus.lower() in sentences[idx + 1].lower():
            ans_text = f"{sent} {sentences[idx + 1]}"
        seen_q_keys.add(q_text.lower())
        seen_ans_keys.add(ans_text.lower())
        questions_out.append({"unit_name": unit_name, "question": q_text, "answer": ans_text})

    if not questions_out:
        raise InsufficientMaterialError(
            "Unable to extract grounded 2-mark questions from the provided text. Please paste explanatory sentences rather than single keywords."
        )

    final_notice = notice
    if len(questions_out) < count:
        shortfall_msg = (
            f"Generated {len(questions_out)} unique question(s) directly supported by your supplied material "
            "(additional notes are needed for more non-duplicate questions)."
        )
        final_notice = f"{notice} {shortfall_msg}".strip() if notice else shortfall_msg

    return {
        "subject_name": subject_name,
        "unit_name": unit_name,
        "questions": questions_out[:count],
        "mode": "local",
        "provider_label": provider_label,
        "notice": final_notice,
    }


def _validate_and_shuffle_mcqs(questions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Strictly validate 4 unique options + exact correct answer mapping, then randomize order."""
    validated: List[Dict[str, Any]] = []
    seen_q = set()

    for item in questions:
        if not isinstance(item, dict):
            continue
        q_text = _normalize_whitespace(str(item.get("question") or ""))
        correct = _normalize_whitespace(str(item.get("correct_answer") or ""))
        explanation = _normalize_whitespace(str(item.get("explanation") or ""))
        topic_label = _normalize_whitespace(str(item.get("topic_label") or ""))[:80]
        raw_options = item.get("options") or []

        if not q_text or not correct or not isinstance(raw_options, list):
            continue
        if q_text.lower() in seen_q:
            continue

        deduped: List[str] = []
        seen_opts = set()
        for opt in raw_options:
            cleaned_opt = _normalize_whitespace(str(opt))
            if cleaned_opt and cleaned_opt.lower() not in seen_opts:
                seen_opts.add(cleaned_opt.lower())
                deduped.append(cleaned_opt)

        # Ensure exactly 4 distinct options and correct_answer matches one of them
        matching_correct = [o for o in deduped if o.lower() == correct.lower()]
        if len(deduped) != 4 or len(matching_correct) != 1:
            continue

        canonical_correct = matching_correct[0]
        if not explanation:
            explanation = f"'{canonical_correct}' is correct according to the supplied study material."

        shuffled_opts = list(deduped)
        random.shuffle(shuffled_opts)
        seen_q.add(q_text.lower())

        validated.append(
            {
                "question": q_text,
                "options": shuffled_opts,
                "correct_answer": canonical_correct,
                "explanation": explanation,
                "topic_label": topic_label,
            }
        )

    random.shuffle(validated)
    return validated


def generate_mcqs(
    text: str,
    subject_name: str = "General",
    count: int = 5,
) -> Dict[str, Any]:
    """Generate randomized 4-option MCQs strictly grounded in supplied study material."""
    count = max(3, min(int(count or 5), 15))
    source = _ensure_sufficient_content(text, min_words=18, require_sentences=True)

    system_prompt = (
        "You are an academic assessment designer. Create unambiguous 4-option multiple-choice questions strictly from the supplied material. "
        "Do NOT create duplicate questions or unsupported claims. "
        "Return ONLY valid JSON with key 'questions', an array of objects with keys: "
        '"question" (string), "options" (array of exactly 4 distinct plausible strings), '
        '"correct_answer" (exact string matching one option), '
        '"explanation" (clear explanation matching the correct answer), '
        '"topic_label" (short topic/unit string from the source if available).'
    )
    user_prompt = (
        f"Subject: {subject_name}\n"
        f"Requested Question Count: {count}\n\n"
        f"Study Material:\n{source}"
    )

    ai_data, provider_label, notice = _call_llm_json(system_prompt, user_prompt)
    if isinstance(ai_data, dict) and isinstance(ai_data.get("questions"), list) and ai_data["questions"]:
        shuffled = _validate_and_shuffle_mcqs(ai_data["questions"][:count])
        if shuffled:
            return {
                "subject_name": subject_name,
                "questions": shuffled,
                "mode": "ai",
                "provider_label": provider_label,
                "notice": None,
            }
        if notice is None and provider_label.startswith("Cloud AI"):
            notice = "Cloud AI returned invalid MCQ options. Generated using local content analysis from your supplied notes."

    # Local grounded MCQ builder: requires at least 4 distinct real terms from the supplied material
    sentences = _split_sentences(source)
    terms = _extract_key_terms(source, limit=max(count * 2, 10))
    candidates = _extract_topic_candidates(source)

    # Collect unique real concept tokens (>= 4 needed to form 1 correct + 3 real distractors)
    distractor_pool: List[str] = []
    seen_pool = set()
    for candidate in terms + [t for _, t in candidates]:
        clean = _normalize_whitespace(candidate)
        if clean and clean.lower() not in seen_pool and len(clean) >= 3:
            seen_pool.add(clean.lower())
            distractor_pool.append(clean)

    if len(distractor_pool) < 4 or len(sentences) < 2:
        raise InsufficientMaterialError(
            "Additional study content is required to create unambiguous 4-option MCQs without fabricating answers. "
            "Please provide at least a paragraph covering 4 or more distinct concepts."
        )

    raw_items: List[Dict[str, Any]] = []
    used_sentences = set()
    used_targets = set()

    for sent in sentences:
        if len(raw_items) >= count:
            break
        if sent in used_sentences or len(sent) > 220:
            continue

        # Find a key term present in this sentence (case-insensitive whole word)
        target = None
        for term in distractor_pool:
            if term.lower() in used_targets:
                continue
            if re.search(rf"\b{re.escape(term)}\b", sent, re.IGNORECASE):
                target = term
                break
        if not target:
            continue

        # Pick 3 distinct real distractors from supplied material (none matching target or appearing in blanked prompt ambiguously)
        distractors = [
            d for d in distractor_pool
            if d.lower() != target.lower()
            and d.lower() not in target.lower()
            and target.lower() not in d.lower()
        ]
        if len(distractors) < 3:
            continue

        random.shuffle(distractors)
        chosen_distractors = distractors[:3]

        blanked = re.sub(rf"\b{re.escape(target)}\b", "______", sent, count=1, flags=re.IGNORECASE)
        if blanked == sent:
            continue

        topic_label = next(
            (u for u, t in candidates if target.lower() in t.lower()),
            subject_name,
        )

        raw_items.append(
            {
                "question": f"Based on your {subject_name} material, fill in the blank: \"{blanked}\"",
                "options": [target] + chosen_distractors,
                "correct_answer": target,
                "explanation": f"From the supplied material: \"{sent}\"",
                "topic_label": topic_label,
            }
        )
        used_sentences.add(sent)
        used_targets.add(target.lower())

    validated = _validate_and_shuffle_mcqs(raw_items)
    if not validated:
        raise InsufficientMaterialError(
            "Unable to extract enough unambiguous multiple-choice items from this text. "
            "Please paste fuller explanatory notes with distinct key concepts."
        )

    final_notice = notice
    if len(validated) < count:
        shortfall = (
            f"Generated {len(validated)} unambiguous MCQ(s) directly supported by your material "
            "(supply more study content to generate larger quizzes)."
        )
        final_notice = f"{notice} {shortfall}".strip() if notice else shortfall

    return {
        "subject_name": subject_name,
        "questions": validated,
        "mode": "local",
        "provider_label": provider_label,
        "notice": final_notice,
    }
